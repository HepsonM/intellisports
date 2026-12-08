"""Máquina do tempo (pré-live): montar uma estratégia por condições e ver como ela teria ido no histórico.

- **Explorar:** roda nas temporadas de exploração (2016/17 a 2022/23), com a odd de sexta/terça e o CLV contra o
  fechamento. Cada configuração nova é um teste registrado e soma 1 no N (a mesma configuração não soma de novo).
  Uma exploração nunca é "aprovada": ela só escolhe o que vale a pena validar.
- **Validar:** roda uma única vez, nas temporadas reservadas (2023/24 a 2025/26), que nenhuma exploração vê. É um
  teste oficial com o critério de sempre (300+ apostas, CLV contra a Pinnacle, Sharpe deflacionado pelo N,
  consistência). Também soma 1 no N.
- **Ranking:** explorações e validações em listas separadas. Liderar a exploração não é prova.
"""

import threading
import uuid
from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from intellisports.evaluation import trials
from intellisports.evaluation.config import TrialConfig
from intellisports.evaluation.settlement import SELECTIONS
from intellisports.models import BacktestRun, TimeMachineRun, Trial
from intellisports.risk_limits import MAX_ODDS, MIN_ODDS
from intellisports.services.leagues import ALL_LEAGUES

EXPLORE_SEASONS = ["2016/17", "2017/18", "2018/19", "2019/20", "2020/21", "2021/22", "2022/23"]
RESERVE_SEASONS = ["2023/24", "2024/25", "2025/26"]
# Ligas europeias com odd de sexta/terça (o Brasileirão não tem pré-fechamento no histórico).
LEAGUES = [key for key, league in ALL_LEAGUES.items() if league.calendar != "year"]
MIN_RANKED_BETS = 100
_ONE_AT_A_TIME = threading.Lock()  # as outras esperam na fila

MARKET_LABEL = {"1x2": "Resultado", "ou": "Mais/menos 2,5 gols", "ah": "Handicap asiático"}
SELECTION_LABEL = {
    "home": "mandante", "draw": "empate", "away": "visitante", "over": "mais de 2,5", "under": "menos de 2,5",
}  # fmt: skip


class Conditions(BaseModel):
    """O que o usuário monta na tela. Os limites de odd ficam dentro da faixa do Agente de Risco."""

    model_config = ConfigDict(extra="forbid")
    market: Literal["1x2", "ou", "ah"]
    selection: Literal["home", "draw", "away", "over", "under"]
    leagues: list[str] = Field(default_factory=lambda: list(LEAGUES), min_length=1)
    price_source: Literal["market_avg", "pinnacle", "bet365", "best_named"] = "market_avg"
    odd_min: float = Field(default=MIN_ODDS, ge=MIN_ODDS, le=MAX_ODDS)
    odd_max: float = Field(default=MAX_ODDS, ge=MIN_ODDS, le=MAX_ODDS)
    prob_min: float | None = Field(default=None, ge=0, le=1)
    prob_max: float | None = Field(default=None, ge=0, le=1)
    ev_min: float | None = Field(default=None, ge=-0.2, le=0.5)
    home_form_min: int | None = Field(default=None, ge=0, le=15)
    home_form_max: int | None = Field(default=None, ge=0, le=15)
    away_form_min: int | None = Field(default=None, ge=0, le=15)
    away_form_max: int | None = Field(default=None, ge=0, le=15)
    home_scored_min: float | None = Field(default=None, ge=0, le=6)
    away_scored_min: float | None = Field(default=None, ge=0, le=6)
    home_conceded_min: float | None = Field(default=None, ge=0, le=6)
    away_conceded_min: float | None = Field(default=None, ge=0, le=6)
    home_rest_min: float | None = Field(default=None, ge=0, le=30)
    away_rest_min: float | None = Field(default=None, ge=0, le=30)
    position_gap_min: int | None = Field(default=None, ge=-25, le=25)
    position_gap_max: int | None = Field(default=None, ge=-25, le=25)
    h2h_home_wins_min: int | None = Field(default=None, ge=0, le=5)

    @model_validator(mode="after")
    def _check(self) -> "Conditions":
        if self.selection not in SELECTIONS[self.market]:
            raise ValueError("Seleção inválida para o mercado.")
        unknown = [league for league in self.leagues if league not in LEAGUES]
        if unknown:
            raise ValueError(f"Liga sem odd de sexta no histórico: {', '.join(unknown)}.")
        if self.odd_min >= self.odd_max:
            raise ValueError("A odd mínima precisa ser menor que a máxima.")
        for low, high in (
            ("prob_min", "prob_max"), ("home_form_min", "home_form_max"), ("away_form_min", "away_form_max"),
            ("position_gap_min", "position_gap_max"),
        ):  # fmt: skip
            a, b = getattr(self, low), getattr(self, high)
            if a is not None and b is not None and a > b:
                raise ValueError("Um mínimo está acima do máximo.")
        self.leagues = sorted(set(self.leagues))
        return self

    def model_params(self) -> dict[str, Any]:
        skip = {"leagues", "odd_min", "odd_max"}
        params = {k: v for k, v in self.model_dump().items() if k not in skip and v is not None}
        if self.ev_min is None:
            params.pop("price_source")  # só o valor contra a Pinnacle usa a fonte dentro do modelo
        return params


def describe(c: Conditions) -> list[str]:
    """As condições em português, na ordem em que aparecem na tela."""
    source = {"market_avg": "média das casas", "pinnacle": "Pinnacle", "bet365": "Bet365", "best_named": "melhor casa"}
    out = [
        f"{MARKET_LABEL[c.market]}: {SELECTION_LABEL[c.selection]}",
        f"odd {c.odd_min:.2f}–{c.odd_max:.2f} ({source[c.price_source]}, sexta/terça)",
    ]
    if c.prob_min is not None or c.prob_max is not None:
        out.append(f"chance sem margem {(c.prob_min or 0):.0%}–{(c.prob_max if c.prob_max is not None else 1):.0%}")
    if c.ev_min is not None:
        out.append(f"valor contra a Pinnacle ≥ {c.ev_min:+.0%}")
    for side, word in (("home", "mandante"), ("away", "visitante")):
        lo, hi = getattr(c, f"{side}_form_min"), getattr(c, f"{side}_form_max")
        if lo is not None or hi is not None:
            out.append(f"forma do {word} (5 jogos) {lo if lo is not None else 0}–{hi if hi is not None else 15} pts")
        if (v := getattr(c, f"{side}_scored_min")) is not None:
            out.append(f"{word} marca ≥ {v:.1f} por jogo (10 jogos)")
        if (v := getattr(c, f"{side}_conceded_min")) is not None:
            out.append(f"{word} sofre ≥ {v:.1f} por jogo (10 jogos)")
        if (v := getattr(c, f"{side}_rest_min")) is not None:
            out.append(f"{word} descansou ≥ {v:g} dias")
    if c.position_gap_min is not None or c.position_gap_max is not None:
        lo = c.position_gap_min if c.position_gap_min is not None else "−∞"
        hi = c.position_gap_max if c.position_gap_max is not None else "+∞"
        out.append(f"mandante acima do visitante na tabela por {lo} a {hi} posições")
    if c.h2h_home_wins_min is not None:
        out.append(f"mandante venceu ≥ {c.h2h_home_wins_min} dos últimos 5 confrontos")
    if len(c.leagues) < len(LEAGUES):
        out.append(f"{len(c.leagues)} ligas")
    return out


def title(c: Conditions) -> str:
    extra = len(describe(c)) - 2
    base = f"{MARKET_LABEL[c.market]} · {SELECTION_LABEL[c.selection]}"
    return f"{base} · {extra} condição{'ões' if extra != 1 else ''}"[:120] if extra else base


def trial_config(c: Conditions, seasons: list[str]) -> TrialConfig:
    # A validação aquece o estado (forma, tabela, confrontos) na última temporada de exploração, sem apostar nela.
    warmup = [EXPLORE_SEASONS[-1]] if seasons == RESERVE_SEASONS else []
    return TrialConfig.model_validate(
        {
            "kind": "strategy",
            "warmup_seasons": warmup,
            "model": {"name": "conditions", "params": c.model_params()},
            "leagues": c.leagues,
            "evaluation_seasons": seasons,
            "betting": {
                "markets": [c.market],
                "price_source": c.price_source,
                "rule": "pick",
                "min_odds": c.odd_min,
                "max_odds": c.odd_max,
            },
        }
    )


class TimeMachineError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _start(db: Session, user_id: uuid.UUID, c: Conditions, role: str, parent: TimeMachineRun | None) -> TimeMachineRun:
    seasons = EXPLORE_SEASONS if role == "explore" else RESERVE_SEASONS
    what = "exploração 2016/17–2022/23" if role == "explore" else "validação nas temporadas reservadas"
    hypothesis = (
        f"Máquina do tempo ({what}): apostar quando {'; '.join(describe(c))}. "
        "Só dados anteriores ao jogo e odd de sexta/terça; CLV contra o fechamento."
    )
    trial, _ = trials.register(db, user_id, f"Máquina do tempo · {title(c)}", hypothesis, trial_config(c, seasons))
    tm = db.scalar(select(TimeMachineRun).where(TimeMachineRun.trial_id == trial.id))
    if tm is None:
        tm = TimeMachineRun(
            user_id=user_id,
            trial_id=trial.id,
            role=role,
            parent_id=parent.id if parent else None,
            title=title(c),
            conditions=c.model_dump(mode="json"),
        )
        db.add(tm)
        db.commit()
    return tm


def _trial(db: Session, tm: TimeMachineRun) -> Trial:
    trial = db.get(Trial, tm.trial_id) if tm.trial_id else None
    if trial is None:  # a chave estrangeira impede; só por segurança
        raise TimeMachineError("not_found", "Teste não encontrado.")
    return trial


def explore(db: Session, user_id: uuid.UUID, c: Conditions) -> tuple[TimeMachineRun, BacktestRun | None]:
    """Registra (se for nova) e roda. A mesma configuração devolve a exploração que já existe, sem rodar de novo."""
    tm = _start(db, user_id, c, "explore", None)
    trial = _trial(db, tm)
    if trials.official_run(db, trial.id) is not None:
        return tm, None
    current = trials.latest_run(db, trial.id)
    if current is not None and current.status == "running":
        return tm, None
    return tm, trials.start_run(db, trial)


# Temporadas reservadas (2023/24–2025/26) gastas como prova: cada validação olha para elas, e configurações vizinhas
# validadas em série acabam "aprendendo" o holdout. A Estratégia 4 (casa lenta) já usou as mesmas temporadas. Depois
# de 3 usos, a validação vira exploração (não prova nada; a prova passa a ser um estudo em jogos novos). 30/11/2026.
HOLDOUT_LIMIT = 3
HOLDOUT_PRIOR_USES = 2  # Estratégias 4 e 6b (casa lenta no 1X2 e nos mercados de gols), nas mesmas temporadas


def holdout_uses(db: Session, user_id: uuid.UUID, before: Any = None) -> int:
    """Quantas vezes as temporadas reservadas já foram usadas como prova (validações + usos anteriores)."""
    q = (
        select(func.count())
        .select_from(TimeMachineRun)
        .where(TimeMachineRun.user_id == user_id, TimeMachineRun.kind == "prelive", TimeMachineRun.role == "validate")
    )
    if before is not None:
        q = q.where(TimeMachineRun.created_at < before)
    return int(db.scalar(q) or 0) + HOLDOUT_PRIOR_USES


def validate(db: Session, user_id: uuid.UUID, explore_id: uuid.UUID) -> tuple[TimeMachineRun, BacktestRun]:
    parent = db.get(TimeMachineRun, explore_id)
    if parent is None or parent.user_id != user_id or parent.role != "explore":
        raise TimeMachineError("not_found", "Exploração não encontrada.")
    if parent.trial_id is None or trials.official_run(db, parent.trial_id) is None:
        raise TimeMachineError("not_ready", "Espere a exploração terminar antes de validar.")
    if db.scalar(select(TimeMachineRun).where(TimeMachineRun.parent_id == parent.id)) is not None:
        raise TimeMachineError("already_validated", "Esta estratégia já foi validada: a validação é uma só.")
    tm = _start(db, user_id, Conditions.model_validate(parent.conditions), "validate", parent)
    if tm.parent_id != parent.id:
        raise TimeMachineError("already_validated", "Esta configuração já foi validada por outra exploração.")
    trial = _trial(db, tm)
    return tm, trials.start_run(db, trial)


def execute(db: Session, tm: TimeMachineRun, run: BacktestRun) -> None:
    trial = _trial(db, tm)
    trials.execute(db, trial, run)
    spent = tm.role == "validate" and holdout_uses(db, tm.user_id, tm.created_at) >= HOLDOUT_LIMIT
    if (tm.role == "explore" or spent) and run.report:
        # Exploração escolhe o que validar; nunca vira componente aprovado (não gera sinais). Validação com as
        # temporadas reservadas já gastas também não prova nada: vale como exploração.
        verdict = dict(run.report.get("verdict") or {})
        verdict["status"] = "exploracao"
        if spent:
            verdict["note"] = (
                f"Temporadas reservadas já usadas {HOLDOUT_LIMIT}+ vezes: esta validação vale só como exploração. "
                "A prova agora é um estudo pré-registrado em jogos novos."
            )
        run.report = {**run.report, "verdict": verdict}
        db.commit()


def run_in_background(session_factory: Callable[[], Session], tm_id: uuid.UUID, run_id: uuid.UUID) -> None:
    def work() -> None:
        # Uma de cada vez: cada rodada lê ~40 mil jogos (~350 MB); duas juntas estourariam a memória da API.
        with _ONE_AT_A_TIME, session_factory() as db:
            tm, run = db.get(TimeMachineRun, tm_id), db.get(BacktestRun, run_id)
            if tm is not None and run is not None:
                execute(db, tm, run)

    threading.Thread(target=work, name=f"time-machine-{run_id}", daemon=True).start()


# --- leitura ---------------------------------------------------------------------------------------------------------


def _summary(db: Session, tm: TimeMachineRun) -> dict[str, Any]:
    trial_id = _trial(db, tm).id
    run = trials.official_run(db, trial_id) or trials.latest_run(db, trial_id)
    report = (run.report or {}) if run else {}
    betting = report.get("betting") or {}
    clv = (betting.get("clv") or {}).get("pinnacle") or {}
    return {
        "id": str(tm.id),
        "trial_id": str(tm.trial_id),
        "role": tm.role,
        "parent_id": str(tm.parent_id) if tm.parent_id else None,
        "title": tm.title,
        "conditions": tm.conditions,
        "description": describe(Conditions.model_validate(tm.conditions)),
        "created_at": tm.created_at.isoformat(),
        "status": run.status if run else "pending",
        "error_code": run.error_code if run else None,
        "bets": betting.get("bets", 0),
        "roi": betting.get("roi"),
        "roi_ci": betting.get("roi_ci"),
        "hit_rate": betting.get("hit_rate"),
        "average_odd": betting.get("average_odd"),
        "clv": clv.get("mean"),
        "clv_p": clv.get("p"),
        "clv_n": clv.get("n"),
        "dsr": betting.get("dsr"),
        "by_season": betting.get("by_season", []),
        "by_league": betting.get("by_league", []),
        "bankroll": betting.get("bankroll", []),
        "verdict": report.get("verdict"),
        "trials_at_run": run.trials_at_run if run else None,
    }


def overview(db: Session, user_id: uuid.UUID) -> dict[str, Any]:
    rows = db.scalars(
        select(TimeMachineRun)
        .where(TimeMachineRun.user_id == user_id, TimeMachineRun.kind == "prelive")
        .order_by(TimeMachineRun.created_at.desc())
    ).all()
    items = [_summary(db, tm) for tm in rows]
    validated_parents = {i["parent_id"] for i in items if i["role"] == "validate"}
    for item in items:
        item["validated"] = item["id"] in validated_parents

    # Sem ranking pelo CLV (convidava a garimpar sorte): as mais recentes primeiro (30/11/2026).
    ranked = [i for i in items if i["role"] == "explore" and i["status"] == "done" and i["bets"] >= MIN_RANKED_BETS]
    n = trials.trial_count(db, user_id)
    return {
        "trials_in_n": n,
        "next_n": n + 1,
        "holdout_used": holdout_uses(db, user_id),
        "holdout_limit": HOLDOUT_LIMIT,
        "explore_seasons": EXPLORE_SEASONS,
        "reserve_seasons": RESERVE_SEASONS,
        "leagues": [{"id": key, "name": ALL_LEAGUES[key].name} for key in LEAGUES],
        "min_ranked_bets": MIN_RANKED_BETS,
        "explorations": ranked,
        "validations": [i for i in items if i["role"] == "validate"],
        "recent": items[:30],
    }


def detail(db: Session, user_id: uuid.UUID, tm_id: uuid.UUID) -> dict[str, Any] | None:
    tm = db.get(TimeMachineRun, tm_id)
    if tm is None or tm.user_id != user_id:
        return None
    if tm.kind == "live":
        from intellisports.services import time_machine_live

        return time_machine_live.detail(db, tm)
    item = _summary(db, tm)
    child = db.scalar(select(TimeMachineRun).where(TimeMachineRun.parent_id == tm.id))
    item["validation"] = _summary(db, child) if child else None
    item["validated"] = child is not None
    return item
