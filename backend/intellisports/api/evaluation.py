"""Avaliador: pré-registro dos testes, execução em segundo plano e relatórios."""

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Response, status
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select

from intellisports.api.deps import DbDep, SettingsDep, UserDep, _session_factory, fail
from intellisports.evaluation import trials as svc
from intellisports.evaluation.config import TrialConfig
from intellisports.evaluation.metrics import CLV_REFERENCES, Criteria
from intellisports.evaluation.staking import PRICE_SOURCES
from intellisports.models import BacktestRun, Trial
from intellisports.risk_limits import MAX_KELLY_FRACTION, MAX_ODDS, MAX_STAKE_FRACTION, MIN_ODDS
from intellisports.services.leagues import LEAGUES, seasons_for
from intellisports.services.odds_math import DEVIG_METHODS

router = APIRouter(prefix="/api/evaluation", tags=["evaluation"])

_RUN_ERRORS = {
    "no_data": "Não há jogos para as ligas e temporadas escolhidas.",
    "internal": "O backtest falhou. Os detalhes ficaram no log do servidor.",
    "interrupted": "A execução foi interrompida antes de terminar.",
    "db_oom": "O banco ficou sem memória durante a leitura (corrigido depois).",
    "oom_bootstrap": "O cálculo do intervalo de confiança estourou a memória (corrigido depois).",
    "implausible_odds": "Invalidada: usou odds corrompidas da fonte, descartadas depois pela regra de plausibilidade.",
    "engine_changed_ruin": "Invalidada: rodou antes de o motor parar as apostas quando a banca quebra.",
}


class RunView(BaseModel):
    id: uuid.UUID
    started_at: datetime
    finished_at: datetime | None
    status: str
    trials_at_run: int
    error_code: str | None
    error_message: str | None


class TrialSummary(BaseModel):
    id: uuid.UUID
    registered_at: datetime
    kind: str
    name: str
    counts_in_n: bool
    leagues: list[str]
    evaluation_seasons: list[str]
    markets: list[str]
    latest_status: str | None
    verdict: str | None
    bets: int | None
    roi: float | None
    clv_pinnacle: float | None


class TrialDetail(TrialSummary):
    hypothesis: str
    expected_result: str | None
    config: dict[str, Any]
    config_hash: str
    runs: list[RunView]
    report: dict[str, Any] | None  # da execução oficial (a primeira concluída)
    official_run_id: uuid.UUID | None


class TrialList(BaseModel):
    trials_in_n: int
    trials: list[TrialSummary]


class RegisterRequest(BaseModel):
    name: str = Field(min_length=3, max_length=120)
    hypothesis: str = Field(min_length=10, max_length=4000)
    expected_result: str | None = Field(default=None, max_length=4000)
    config: dict[str, Any]


def _run_view(run: BacktestRun) -> RunView:
    return RunView(
        id=run.id,
        started_at=run.started_at,
        finished_at=run.finished_at,
        status=run.status,
        trials_at_run=run.trials_at_run,
        error_code=run.error_code,
        error_message=_RUN_ERRORS.get(run.error_code or "") if run.error_code else None,
    )


def _summary(db: DbDep, trial: Trial) -> dict[str, Any]:
    config = trial.config
    latest = svc.latest_run(db, trial.id)
    official = svc.official_run(db, trial.id)
    betting = ((official.report or {}).get("betting") or {}) if official else {}
    return {
        "id": trial.id,
        "registered_at": trial.registered_at,
        "kind": trial.kind,
        "name": trial.name,
        "counts_in_n": trial.counts_in_n,
        "leagues": config.get("leagues", []),
        "evaluation_seasons": config.get("evaluation_seasons", []),
        "markets": (config.get("betting") or {}).get("markets", ["1x2"]),
        "latest_status": latest.status if latest else None,
        "verdict": ((official.report or {}).get("verdict") or {}).get("status") if official else None,
        "bets": betting.get("bets"),
        "roi": betting.get("roi"),
        "clv_pinnacle": ((betting.get("clv") or {}).get("pinnacle") or {}).get("mean"),
    }


def _owned(db: DbDep, user_id: uuid.UUID, trial_id: uuid.UUID) -> Trial:
    trial = db.get(Trial, trial_id)
    if trial is None or trial.user_id != user_id:
        fail(status.HTTP_404_NOT_FOUND, "not_found", "Teste não encontrado.")
    return trial


@router.get("/options")
def options(user: UserDep) -> dict[str, Any]:
    """O que o formulário de pré-registro pode oferecer nesta fase."""
    return {
        "leagues": [{"id": lg.id, "name": lg.name, "seasons": seasons_for(lg)} for lg in LEAGUES.values()],
        "models": [
            {"name": "market", "label": "O próprio mercado (controle)", "control_only": True},
            {"name": "market_noise", "label": "Mercado com ruído (controle)", "control_only": True},
            {"name": "elo", "label": "Elo (só 1X2)", "control_only": False},
            {"name": "dixon_coles", "label": "Dixon-Coles (1X2, mais/menos, handicap)", "control_only": False},
            {"name": "table_context", "label": "Contexto da tabela (indica o time motivado)", "control_only": False},
        ],
        "markets": ["1x2", "ou", "ah"],
        "rules": ["value", "pick", "favorite", "longshot", "home"],
        "price_sources": list(PRICE_SOURCES),
        "devig_methods": list(DEVIG_METHODS),
        "clv_references": list(CLV_REFERENCES),
        "limits": {
            "max_stake_fraction": MAX_STAKE_FRACTION,
            "max_kelly_fraction": MAX_KELLY_FRACTION,
            "min_odds": MIN_ODDS,
            "max_odds": MAX_ODDS,
        },
        "criteria": vars(Criteria()),
    }


@router.get("/trials")
def list_trials(user: UserDep, db: DbDep) -> TrialList:
    rows = db.scalars(select(Trial).where(Trial.user_id == user.id).order_by(Trial.registered_at.desc())).all()
    return TrialList(trials_in_n=svc.trial_count(db, user.id), trials=[TrialSummary(**_summary(db, t)) for t in rows])


@router.get("/trials/{trial_id}")
def get_trial(trial_id: uuid.UUID, user: UserDep, db: DbDep) -> TrialDetail:
    trial = _owned(db, user.id, trial_id)
    runs = db.scalars(
        select(BacktestRun).where(BacktestRun.trial_id == trial.id).order_by(BacktestRun.started_at.desc())
    ).all()
    official = svc.official_run(db, trial.id)
    return TrialDetail(
        **_summary(db, trial),
        hypothesis=trial.hypothesis,
        expected_result=trial.expected_result,
        config=trial.config,
        config_hash=trial.config_hash,
        runs=[_run_view(r) for r in runs],
        report=official.report if official else None,
        official_run_id=official.id if official else None,
    )


@router.post("/trials", status_code=status.HTTP_201_CREATED)
def register_trial(body: RegisterRequest, user: UserDep, db: DbDep, response: Response) -> TrialSummary:
    try:
        config = TrialConfig.model_validate(body.config)
    except ValidationError as error:
        first = error.errors()[0]
        message = str(first.get("msg", "Configuração inválida.")).removeprefix("Value error, ")
        fail(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_config", message)
    trial, created = svc.register(db, user.id, body.name, body.hypothesis, config, body.expected_result)
    if not created:
        response.status_code = status.HTTP_200_OK  # a mesma configuração já estava registrada
    return TrialSummary(**_summary(db, trial))


@router.post("/trials/{trial_id}/runs", status_code=status.HTTP_202_ACCEPTED)
def start_run(trial_id: uuid.UUID, user: UserDep, db: DbDep, settings: SettingsDep) -> RunView:
    trial = _owned(db, user.id, trial_id)
    try:
        run = svc.start_run(db, trial)
    except svc.TrialError as error:
        fail(status.HTTP_409_CONFLICT, error.code, error.message)
    svc.run_in_background(_session_factory(settings.database_url.get_secret_value()), trial.id, run.id)
    return _run_view(run)
