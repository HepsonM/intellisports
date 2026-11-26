"""Regras pré-live: avaliadas uma vez por jogo, antes do apito, quando as odds pré-jogo são gravadas (~1 hora antes).

Condições a partir da tabela de frequências (últimos 10 jogos em casa do mandante e 10 fora do visitante, só jogos
anteriores ao apito) e das odds pré-jogo da API-Football. Mercados: mais e menos de 2,5 gols, vitória do mandante e do
visitante. O preço da entrada é a **média das casas** (a mesma convenção do Avaliador); a chance "que o mercado dava"
é a da Pinnacle sem margem quando ela existe (mais afiada), senão a da média.

Mesmas regras das regras ao vivo: cada uma é pré-registro e soma 1 no N; o disparo vira entrada simulada no Diário,
liquidada pelo placar final. Atenção: frequência alta não é valor. A Fase 4 mostrou que é difícil bater o mercado
antes do jogo; a "vantagem da frequência" precisa provar que não é ruído de 10 jogos.
"""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.models import AlertEvent, AlertRule, Match, PrematchOdds, Team, as_utc
from intellisports.services import frequencies, notifications, odds_math

SOURCE = "api_football"
TARGETS = {
    "pre_over25": "Mais de 2,5 gols (pré-jogo)",
    "pre_under25": "Menos de 2,5 gols (pré-jogo)",
    "pre_home": "Vitória do mandante (pré-jogo)",
    "pre_away": "Vitória do visitante (pré-jogo)",
}
# Mercado-alvo -> (célula da tabela de frequências, se a frequência é do lado contrário, mercado e seleção nas odds)
TARGET_MAP: dict[str, tuple[str, bool, str, str]] = {
    "pre_over25": ("o25", False, "ou2.5", "over"),
    "pre_under25": ("o25", True, "ou2.5", "under"),
    "pre_home": ("home", False, "1x2", "home"),
    "pre_away": ("away", False, "1x2", "away"),
}


class PreliveConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["prelive"] = "prelive"
    leagues: list[str] = Field(default_factory=list)  # vazio = todas as competições coletadas
    target: Literal["pre_over25", "pre_under25", "pre_home", "pre_away"] = "pre_over25"
    min_games: int = Field(default=16, ge=8, le=20)  # jogos com o dado, somando os dois times
    min_over25: float = Field(default=0.0, ge=0, le=1)
    max_over25: float = Field(default=1.0, ge=0, le=1)
    min_over15: float = Field(default=0.0, ge=0, le=1)
    min_btts: float = Field(default=0.0, ge=0, le=1)
    min_home_win: float = Field(default=0.0, ge=0, le=1)
    min_away_win: float = Field(default=0.0, ge=0, le=1)
    min_edge: float | None = Field(default=None, ge=-1, le=1)  # frequência do alvo − chance do mercado sem margem
    odd_min: float = Field(default=1.01, ge=1.01, le=100)
    odd_max: float = Field(default=100.0, ge=1.01, le=100)

    @model_validator(mode="after")
    def _check(self) -> "PreliveConfig":
        if self.min_over25 > self.max_over25:
            raise ValueError("A frequência mínima de +2,5 precisa ser menor que a máxima.")
        if self.odd_min > self.odd_max:
            raise ValueError("A odd mínima precisa ser menor que a máxima.")
        return self


def is_prelive(config: dict[str, Any] | None) -> bool:
    return bool(config) and (config or {}).get("kind") == "prelive"


def _market(row: PrematchOdds | None, market: str, selection: str) -> tuple[float | None, float | None]:
    """(odd da média das casas, chance sem margem da Pinnacle ou, sem ela, da média)."""
    if row is None or not row.books:
        return None, None
    prices = row.prices or {}
    avg = (prices.get("market_avg") or {}).get(market)
    if not avg or selection not in avg:
        return None, None
    reference = (prices.get("pinnacle") or {}).get(market) or avg
    keys = ["home", "draw", "away"] if market == "1x2" else ["over", "under"]
    if not all(k in reference for k in keys):
        reference = avg
    fair = odds_math.fair_probabilities([reference[k] for k in keys])
    return float(avg[selection]), fair[keys.index(selection)]


def check(config: PreliveConfig, row: frequencies.MatchRow, odd: float | None, fair: float | None) -> bool:
    cells = {c.market: c for c in row.cells}

    def freq(key: str) -> float | None:
        cell = cells.get(key)
        return cell.frequency if cell is not None and cell.n >= config.min_games else None

    # (célula, mínimo, máximo): limite 0 e 1 querem dizer "não exige".
    bounds = [
        ("o25", config.min_over25, config.max_over25),
        ("o15", config.min_over15, 1.0),
        ("btts", config.min_btts, 1.0),
        ("home", config.min_home_win, 1.0),
        ("away", config.min_away_win, 1.0),
    ]
    for key, low, high in bounds:
        if low <= 0 and high >= 1:
            continue
        value = freq(key)
        if value is None or not low <= value <= high:
            return False
    if odd is None or not config.odd_min <= odd <= config.odd_max:
        return False
    if config.min_edge is not None:
        cell_key, inverted, _, _ = TARGET_MAP[config.target]
        value = freq(cell_key)
        if value is None or fair is None:
            return False
        if (1 - value if inverted else value) - fair < config.min_edge:
            return False
    return True


def evaluate_match(db: Session, match: Match, now: datetime) -> list[AlertEvent]:
    """Avalia as regras pré-live ativas para o jogo (uma vez por regra e jogo). Só antes do apito."""
    if now >= as_utc(match.kickoff_utc):
        return []
    rules = [r for r in db.scalars(select(AlertRule).where(AlertRule.active.is_(True))) if is_prelive(r.config)]
    if not rules:
        return []
    odds_row = db.get(PrematchOdds, (match.id, SOURCE))
    home = (db.get(Team, match.home_team_id) or Team(name="Mandante")).name
    away = (db.get(Team, match.away_team_id) or Team(name="Visitante")).name
    row = frequencies.match_row(db, match, home, away)
    created = []
    for rule in rules:
        config = PreliveConfig.model_validate(rule.config)
        if config.leagues and match.league not in config.leagues:
            continue
        done = db.scalar(select(AlertEvent.id).where(AlertEvent.rule_id == rule.id, AlertEvent.match_id == match.id))
        if done is not None:
            continue
        _, _, market, selection = TARGET_MAP[config.target]
        odd, fair = _market(odds_row, market, selection)
        if not check(config, row, odd, fair):
            continue
        side = {"pre_home": "home", "pre_away": "away"}.get(config.target)
        event = AlertEvent(
            rule_id=rule.id,
            match_id=match.id,
            at=now,
            minute=0,
            home_goals=0,
            away_goals=0,
            side=side,
            market=config.target,
            line=2.5 if market == "ou2.5" else None,
            odd=odd,
            fair=fair,
            message=(
                f"{rule.name}: {home} × {away}, antes do apito. {TARGETS[config.target]}: odd média {odd:.2f}"
                + (f" ({fair:.0%} sem a margem)." if fair is not None else ".")
            ),
        )
        db.add(event)
        created.append(event)
        notifications.notify(db, rule.user_id, "alert", f"Pré-live: {rule.name}", event.message, "/diario", now)
    if created:
        db.commit()
    return created


def profit_for(match: Match, market: str, odd: float) -> float | None:
    """Lucro de 1 unidade à odd, pelo placar final; None se o jogo não terminou."""
    if match.status != "finished" or match.home_goals is None or match.away_goals is None:
        return None
    hg, ag = match.home_goals, match.away_goals
    won = {
        "pre_over25": hg + ag > 2.5,
        "pre_under25": hg + ag < 2.5,
        "pre_home": hg > ag,
        "pre_away": ag > hg,
    }.get(market)
    if won is None:
        return None
    return odd - 1.0 if won else -1.0


def settle(match: Match, alert: AlertEvent) -> float | None:
    """Lucro de 1 unidade à odd do disparo, pelo placar final."""
    if alert.odd is None or alert.market is None:
        return None
    return profit_for(match, alert.market, alert.odd)


# Regras-modelo pré-live (leituras comuns de analistas; não testadas: cada uma soma 1 no N).
UNTESTED = "Leitura comum entre analistas de pré-jogo, ainda não testada. "
PRELIVE_DEFAULT_RULES: list[dict[str, Any]] = [
    {
        "name": "Modelo · Pré-live: times de muitos gols (+2,5)",
        "hypothesis": UNTESTED + "Quando o mandante em casa e o visitante fora passaram de 2,5 gols em 70%+ dos jogos "
        "e ambos marcaram em 60%+, o mais de 2,5 sai mais vezes do que a odd indica.",
        "config": {
            "kind": "prelive",
            "target": "pre_over25",
            "min_over25": 0.7,
            "min_btts": 0.6,
            "odd_min": 1.5,
            "odd_max": 2.5,
        },
    },
    {
        "name": "Modelo · Pré-live: times de poucos gols (−2,5)",
        "hypothesis": UNTESTED + "Quando os dois times passaram de 2,5 gols em 30% ou menos dos jogos, o menos de 2,5 "
        "sai mais vezes do que a odd indica.",
        "config": {"kind": "prelive", "target": "pre_under25", "max_over25": 0.3, "odd_min": 1.5, "odd_max": 2.5},
    },
    {
        "name": "Modelo · Pré-live: mandante forte em casa",
        "hypothesis": UNTESTED + "Mandante que venceu 70%+ em casa contra visitante que perde fora vence mais do que a "
        "odd indica.",
        "config": {"kind": "prelive", "target": "pre_home", "min_home_win": 0.7, "odd_min": 1.4, "odd_max": 2.2},
    },
    {
        "name": "Modelo · Pré-live: frequência acima do mercado (+2,5)",
        "hypothesis": UNTESTED + "Quando a frequência de mais de 2,5 gols dos dois times supera em 15 pontos a chance "
        "que o mercado dá (sem margem), o mercado está subestimando os gols.",
        "config": {"kind": "prelive", "target": "pre_over25", "min_edge": 0.15, "min_games": 18},
    },
]


def register_defaults(db: Session, user_id: uuid.UUID, now: datetime) -> list[AlertRule]:
    existing = set(db.scalars(select(AlertRule.name).where(AlertRule.user_id == user_id)))
    created = []
    for item in PRELIVE_DEFAULT_RULES:
        if item["name"] in existing:
            continue
        config = PreliveConfig.model_validate(item["config"])
        rule = AlertRule(
            user_id=user_id,
            created_at=now,
            name=item["name"],
            hypothesis=item["hypothesis"],
            config=config.model_dump(),
            active=True,
        )
        db.add(rule)
        created.append(rule)
    db.commit()
    return created
