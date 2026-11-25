"""Motor de alertas ao vivo (Fase 7): regras do usuário avaliadas a cada foto do jogo.

Exemplo: "minuto 60–80, empate, pressão do mandante acima de 60 por 6 minutos, com pelo menos 1 finalização no gol
e 2 escanteios dele nos últimos 10 minutos → avisar", com período de silêncio entre avisos.

Pela regra 7, **toda regra registrada soma no N de tentativas**: inventar regras olhando jogos é uma forma de
tentar até achar algo. O alerta é um aviso para olhar o jogo; não registra aposta nem passa pelo Agente de Risco.

Condições do **time em foco** (o que está pressionando): pressão sustentada, chutes no gol, chutes, escanteios e xG
nos últimos 10 minutos, posse nos últimos 5, cartão vermelho e Forte Pressão.

Cada regra declara o **mercado-alvo** (próximo gol do time em foco, ou mais gols na linha principal). No disparo, o
alerta grava a odd ao vivo daquele minuto (API-Football, provável bet365, só estudo) e a chance do mercado sem margem.
O resultado de cada regra mostra acertos, odd média, chance que o mercado dava e o ROI que teria tido apostando 1
unidade por alerta, sempre com o tamanho da amostra. Sem histórico minuto a minuto, não há backtest antigo.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from intellisports.evaluation import settlement
from intellisports.models import AlertEvent, AlertRule, LiveEvent, LiveOdds, LiveSnapshot, Match, Team, as_utc
from intellisports.services import live_insights, notifications, odds_math, pressure

FOLLOW_UP_MINUTES = 15
WINDOW = 10
MARKET_MAX_AGE = timedelta(minutes=3)  # odd ao vivo mais velha que isso não vale para o alerta
TARGETS = {"next_goal_side": "Próximo gol do time em foco", "over_main": "Mais gols na linha principal"}


class RuleConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    minute_from: int = Field(default=0, ge=0, le=120)
    minute_to: int = Field(default=95, ge=0, le=125)
    score_state: Literal["any", "level", "home_ahead", "away_ahead", "not_level"] = "any"
    max_total_goals: int | None = Field(default=None, ge=0, le=15)
    pressure_side: Literal["none", "home", "away", "either", "losing"] = "either"
    pressure_min: float = Field(default=60.0, ge=0, le=100)
    pressure_minutes: int = Field(default=5, ge=1, le=30)
    min_shots_on_10: int = Field(default=0, ge=0, le=20)  # do time pressionando, nos últimos 10 minutos
    min_corners_10: int = Field(default=0, ge=0, le=20)
    min_shots_10: int = Field(default=0, ge=0, le=30)
    min_xg_10: float = Field(default=0.0, ge=0, le=5)
    min_possession_5: float = Field(default=0.0, ge=0, le=100)  # posse do time em foco nos últimos 5 minutos, %
    red_card: Literal["any", "opponent_down", "no_red"] = "any"
    require_strong_pressure: bool = False
    target: Literal["next_goal_side", "over_main"] = "next_goal_side"
    cooldown_minutes: int = Field(default=15, ge=1, le=120)

    @model_validator(mode="after")
    def _check(self) -> "RuleConfig":
        if self.minute_from > self.minute_to:
            raise ValueError("O minuto inicial precisa ser menor que o final.")
        if self.pressure_side == "none" and self.target == "next_goal_side":
            # Sem time em foco não há "próximo gol dele": vale o mercado de gols (também nas regras antigas, que não
            # tinham mercado-alvo e continuam disparando do mesmo jeito).
            self.target = "over_main"
        return self


def count_rules(db: Session, user_id: uuid.UUID) -> int:
    return int(db.scalar(select(func.count()).select_from(AlertRule).where(AlertRule.user_id == user_id)) or 0)


def _window_sum(snapshots: list[LiveSnapshot], side: str, key: str, minute: int) -> float:
    """Quanto o time acumulou numa estatística nos últimos 10 minutos (pela diferença entre fotos)."""
    current = snapshots[-1].stats.get(side, {}).get(key, 0.0) if snapshots else 0.0
    before = [s for s in snapshots if s.minute <= minute - WINDOW]
    base = before[-1].stats.get(side, {}).get(key, 0.0) if before else 0.0
    return max(0.0, float(current) - float(base))


@dataclass(frozen=True)
class Check:
    ok: bool
    side: str | None
    reason: str


def _reds(events: list[LiveEvent], side: str) -> int:
    return sum(1 for e in events if e.type == "Card" and "Red" in e.detail and e.side == side)


def check(
    config: RuleConfig,
    snapshots: list[LiveSnapshot],
    points: list[pressure.PressurePoint],
    events: list[LiveEvent] | None = None,
) -> Check:
    if not snapshots:
        return Check(False, None, "sem fotos")
    last = snapshots[-1]
    minute, hg, ag = last.minute, last.home_goals, last.away_goals
    if not config.minute_from <= minute <= config.minute_to:
        return Check(False, None, "fora da faixa de minutos")
    states = {
        "any": True,
        "level": hg == ag,
        "home_ahead": hg > ag,
        "away_ahead": ag > hg,
        "not_level": hg != ag,
    }
    if not states[config.score_state]:
        return Check(False, None, "placar diferente do pedido")
    if config.max_total_goals is not None and hg + ag > config.max_total_goals:
        return Check(False, None, "gols demais")
    if config.pressure_side == "none":
        return Check(True, None, "condições de minuto e placar")
    if config.pressure_side == "losing":
        if hg == ag:
            return Check(False, None, "ninguém está perdendo")
        sides = ["home" if hg < ag else "away"]
    elif config.pressure_side == "either":
        sides = ["home", "away"]
    else:
        sides = [config.pressure_side]
    possession = live_insights.recent_possession(snapshots)
    strong = live_insights.strong_pressure(points) if config.require_strong_pressure else None
    for side in sides:
        other = "away" if side == "home" else "home"
        if pressure.sustained_minutes(points, side, config.pressure_min) < config.pressure_minutes:
            continue
        if _window_sum(snapshots, side, "shots_on", minute) < config.min_shots_on_10:
            continue
        if _window_sum(snapshots, side, "corners", minute) < config.min_corners_10:
            continue
        if _window_sum(snapshots, side, "shots", minute) < config.min_shots_10:
            continue
        if _window_sum(snapshots, side, "xg", minute) < config.min_xg_10:
            continue
        if config.min_possession_5 > 0:
            if not possession:
                continue
            home_share = possession[-1][1]
            if (home_share if side == "home" else 100 - home_share) < config.min_possession_5:
                continue
        if config.red_card != "any":
            cards = events or []
            if config.red_card == "opponent_down" and _reds(cards, other) <= _reds(cards, side):
                continue
            if config.red_card == "no_red" and (_reds(cards, "home") or _reds(cards, "away")):
                continue
        if config.require_strong_pressure and strong != side:
            continue
        return Check(True, side, "pressão sustentada")
    return Check(False, None, "pressão abaixo do pedido")


def evaluate(
    db: Session, user_id: uuid.UUID, match: Match, now: datetime, source: str = "api_football"
) -> list[AlertEvent]:
    rules = list(db.scalars(select(AlertRule).where(AlertRule.user_id == user_id, AlertRule.active.is_(True))))
    if not rules:
        return []
    snapshots = list(
        db.scalars(
            select(LiveSnapshot)
            .where(LiveSnapshot.match_id == match.id, LiveSnapshot.source == source)
            .order_by(LiveSnapshot.captured_at)
        )
    )
    if not snapshots:
        return []
    points = pressure.series(pressure.snapshot_points(snapshots))
    events = list(db.scalars(select(LiveEvent).where(LiveEvent.match_id == match.id, LiveEvent.source == source)))
    last = snapshots[-1]
    live_odds = db.scalar(
        select(LiveOdds).where(LiveOdds.match_id == match.id).order_by(LiveOdds.captured_at.desc()).limit(1)
    )
    if live_odds is not None and (
        live_odds.blocked or abs(as_utc(live_odds.captured_at) - as_utc(last.captured_at)) > MARKET_MAX_AGE
    ):
        live_odds = None
    names = {
        "home": (db.get(Team, match.home_team_id) or Team(name="Mandante")).name,
        "away": (db.get(Team, match.away_team_id) or Team(name="Visitante")).name,
    }
    created = []
    for rule in rules:
        config = RuleConfig.model_validate(rule.config)
        result = check(config, snapshots, points, events)
        if not result.ok:
            continue
        previous = db.scalar(
            select(func.max(AlertEvent.minute)).where(AlertEvent.rule_id == rule.id, AlertEvent.match_id == match.id)
        )
        if previous is not None and last.minute - previous < config.cooldown_minutes:
            continue
        who = f" Pressão de {names[result.side]}." if result.side else ""
        line, odd, fair = market_at(live_odds, config.target, result.side)
        price = f" Mercado agora: odd {odd:.2f} ({fair:.0%} sem a margem)." if odd is not None and fair else ""
        event = AlertEvent(
            side=result.side,
            market=config.target,
            line=line,
            odd=odd,
            fair=fair,
            rule_id=rule.id,
            match_id=match.id,
            at=now,
            minute=last.minute,
            home_goals=last.home_goals,
            away_goals=last.away_goals,
            message=(
                f"{rule.name}: {names['home']} {last.home_goals} × {last.away_goals} {names['away']}, "
                f"{last.minute}'.{who}{price} "
                + (
                    "Dados ao vivo da Sportmonks, com cerca de 1 minuto de atraso."
                    if source == "sportmonks"
                    else "Dados da API-Football, com cerca de 1 minuto de atraso."
                )
            ),
        )
        db.add(event)
        created.append(event)
        notifications.notify(db, user_id, "alert", f"Alerta: {rule.name}", event.message, "/ao-vivo", now)
    if created:
        db.commit()
    return created


def market_at(row: LiveOdds | None, target: str, side: str | None) -> tuple[float | None, float | None, float | None]:
    """(linha, odd, chance sem margem) do mercado-alvo na foto de odds ao vivo; tudo vazio se não houver."""
    if row is None:
        return None, None, None
    markets = row.markets or {}
    if target == "next_goal_side" and side in ("home", "away"):
        q = markets.get("next_goal")
        if not q:
            return None, None, None
        fair = odds_math.fair_probabilities([q["home"], q["none"], q["away"]])
        return None, float(q[side]), fair[0] if side == "home" else fair[2]
    if target == "over_main":
        q = markets.get("ou")
        if not q or q.get("line") is None:
            return None, None, None
        fair = odds_math.fair_probabilities([q["over"], q["under"]])
        return float(q["line"]), float(q["over"]), fair[0]
    return None, None, None


def _goals_after(db: Session, alert: AlertEvent) -> list[LiveEvent]:
    return list(
        db.scalars(
            select(LiveEvent)
            .where(
                LiveEvent.match_id == alert.match_id,
                LiveEvent.source == "api_football",
                LiveEvent.type == "Goal",
                LiveEvent.detail != "Missed Penalty",
                LiveEvent.minute > alert.minute,
            )
            .order_by(LiveEvent.minute, LiveEvent.extra)
        )
    )


def settle(db: Session, alert: AlertEvent) -> float | None:
    """Lucro de 1 unidade à odd gravada no disparo; None se ainda não dá para saber ou se não havia odd."""
    if alert.odd is None or alert.market is None:
        return None
    match = db.get(Match, alert.match_id)
    if match is None:
        return None
    finished = match.status == "finished"
    if alert.market == "next_goal_side":
        goals = _goals_after(db, alert)
        if goals:
            return alert.odd - 1.0 if goals[0].side == alert.side else -1.0
        return -1.0 if finished else None
    if alert.market == "over_main" and finished and alert.line is not None:
        if match.home_goals is None or match.away_goals is None:
            return None
        return settlement.profit("ou", alert.line, "over", alert.odd, match.home_goals, match.away_goals)
    return None


@dataclass(frozen=True)
class RuleStats:
    alerts: int
    evaluated: int  # alertas de jogos já encerrados
    goal_after: int  # com gol nos 15 minutos seguintes
    with_odds: int = 0  # alertas com odd ao vivo gravada no disparo
    settled: int = 0  # desses, já decididos
    wins: float = 0.0  # meio ganho conta meio
    profit: float = 0.0  # 1 unidade por alerta, à odd do disparo
    avg_odd: float | None = None
    market_prob: float | None = None  # chance média que o mercado dava (sem margem)


def _win_share(result: float, odd: float) -> float:
    """1 = ganhou, 0,5 = meio ganho, 0 = devolvida ou perdida."""
    if result <= 1e-9:
        return 0.0
    return 1.0 if result >= (odd - 1.0) - 1e-9 else 0.5


def rule_stats(db: Session, rule_id: int) -> RuleStats:
    events = list(db.scalars(select(AlertEvent).where(AlertEvent.rule_id == rule_id)))
    evaluated = goal_after = settled = 0
    wins = profit = 0.0
    odds: list[float] = []
    probs: list[float] = []
    for e in events:
        result = settle(db, e)
        if e.odd is not None and result is not None:
            settled += 1
            profit += result
            wins += _win_share(result, e.odd)
            odds.append(e.odd)
            if e.fair is not None:
                probs.append(e.fair)
        match = db.get(Match, e.match_id)
        if match is None or match.status != "finished":
            continue
        evaluated += 1
        goal = db.scalar(
            select(func.count())
            .select_from(LiveEvent)
            .where(
                LiveEvent.match_id == e.match_id,
                LiveEvent.type == "Goal",
                LiveEvent.detail != "Missed Penalty",
                LiveEvent.minute > e.minute,
                LiveEvent.minute <= e.minute + FOLLOW_UP_MINUTES,
            )
        )
        goal_after += 1 if goal else 0
    return RuleStats(
        alerts=len(events),
        evaluated=evaluated,
        goal_after=goal_after,
        with_odds=sum(1 for e in events if e.odd is not None),
        settled=settled,
        wins=wins,
        profit=profit,
        avg_odd=sum(odds) / len(odds) if odds else None,
        market_prob=sum(probs) / len(probs) if probs else None,
    )
