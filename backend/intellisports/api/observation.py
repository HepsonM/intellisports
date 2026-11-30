"""Observação no papel (Fase 9): começar (congela o protocolo), acompanhar e gerar o relatório final."""

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, status
from pydantic import BaseModel

from intellisports.api.deps import DbDep, UserDep, fail
from intellisports.models import Observation, as_utc
from intellisports.services import health
from intellisports.services import observation as obs_service

router = APIRouter(prefix="/api/observation", tags=["observation"])


class ObservationView(BaseModel):
    started: bool
    protocol: dict[str, Any]
    protocol_hash: str | None
    started_at: datetime | None
    min_end_at: datetime | None
    finished_at: datetime | None
    auto_track: bool
    can_finish: bool
    report: dict[str, Any] | None
    collection: list[dict[str, Any]]


class AutoTrackBody(BaseModel):
    active: bool


def _view(db: DbDep, obs: Observation | None) -> ObservationView:
    now = datetime.now(UTC)
    if obs is None:
        return ObservationView(
            started=False,
            protocol=obs_service.PROTOCOL,
            protocol_hash=None,
            started_at=None,
            min_end_at=None,
            finished_at=None,
            auto_track=False,
            can_finish=False,
            report=None,
            collection=obs_service.collection_section(db),
        )
    report = obs.final_report if obs.final_report is not None else obs_service.report(db, obs, now)
    return ObservationView(
        started=True,
        protocol=obs.protocol,
        protocol_hash=obs.protocol_hash,
        started_at=as_utc(obs.started_at),
        min_end_at=as_utc(obs.min_end_at),
        finished_at=as_utc(obs.finished_at) if obs.finished_at else None,
        auto_track=obs.auto_track,
        can_finish=obs.finished_at is None and now >= as_utc(obs.min_end_at),
        report=report,
        collection=obs_service.collection_section(db),
    )


def _required(db: DbDep, user: UserDep) -> Observation:
    obs = obs_service.get(db, user.id)
    if obs is None:
        fail(status.HTTP_409_CONFLICT, "not_started", "A observação ainda não começou.")
    return obs


@router.get("")
def show(user: UserDep, db: DbDep) -> ObservationView:
    return _view(db, obs_service.get(db, user.id))


@router.get("/progress")
def progress(user: UserDep, db: DbDep) -> list[dict[str, Any]]:
    """Andamento de cada protocolo para o Painel (sem resultado; ele só aparece na regra de parada)."""
    obs = obs_service.get(db, user.id)
    if obs is None:
        return []
    now = datetime.now(UTC)
    return health.forecast(db, obs_service.progress(obs_service.report(db, obs, now)), now)


@router.get("/health")
def collection_health(user: UserDep, db: DbDep) -> dict[str, Any]:
    """Problemas da coleta agora (coletor parado, tarefa falhando ou atrasada, jogo sem fotos, cota baixa)."""
    now = datetime.now(UTC)
    return {"checked_at": now.isoformat(), "problems": health.check(db, now)}


@router.get("/studies")
def studies(user: UserDep, db: DbDep) -> dict[str, Any]:
    """Tela Estudos: N de tentativas e o andamento de cada protocolo (sem resultado até a regra de parada)."""
    from intellisports.evaluation.trials import trial_count

    obs = obs_service.get(db, user.id)
    now = datetime.now(UTC)
    items = health.forecast(db, obs_service.progress(obs_service.report(db, obs, now)), now) if obs else []
    return {"trials_in_n": trial_count(db, user.id), "studies": items}


@router.post("/start")
def start(user: UserDep, db: DbDep) -> ObservationView:
    try:
        obs = obs_service.start(db, user, datetime.now(UTC))
    except obs_service.ObservationError as error:
        fail(status.HTTP_409_CONFLICT, error.code, error.message)
    return _view(db, obs)


@router.put("/auto-track")
def auto_track(body: AutoTrackBody, user: UserDep, db: DbDep) -> ObservationView:
    obs = _required(db, user)
    if obs.finished_at is not None:
        fail(status.HTTP_409_CONFLICT, "finished", "A observação já terminou.")
    obs_service.set_auto_track(db, obs, body.active)
    return _view(db, obs)


@router.post("/pressure-v2")
def register_pressure_v2(user: UserDep, db: DbDep) -> ObservationView:
    """Registra o protocolo v2 da pressão (congelado, soma 1 no N)."""
    try:
        obs_service.register_pressure_v2(db, user, datetime.now(UTC))
    except obs_service.ObservationError as error:
        fail(status.HTTP_409_CONFLICT, error.code, error.message)
    return _view(db, obs_service.get(db, user.id))


@router.post("/early-corners")
def register_early_corners(user: UserDep, db: DbDep) -> ObservationView:
    """Registra o protocolo do escanteio nos 10 primeiros minutos (congelado, soma 1 no N)."""
    from intellisports.services import early_corners_protocol

    try:
        early_corners_protocol.register(db, user, datetime.now(UTC))
    except obs_service.ObservationError as error:
        fail(status.HTTP_409_CONFLICT, error.code, error.message)
    return _view(db, obs_service.get(db, user.id))


@router.post("/goal-signal")
def register_goal_signal(user: UserDep, db: DbDep) -> ObservationView:
    """Registra o protocolo "quando o gol tende a sair" (congelado, soma 1 no N)."""
    from intellisports.services import goal_signal_protocol

    try:
        goal_signal_protocol.register(db, user, datetime.now(UTC))
    except obs_service.ObservationError as error:
        fail(status.HTTP_409_CONFLICT, error.code, error.message)
    return _view(db, obs_service.get(db, user.id))


@router.post("/pressure-odds")
def register_pressure_odds(user: UserDep, db: DbDep) -> ObservationView:
    """Registra o protocolo da pressão contra a odd ao vivo (congelado, soma 1 no N)."""
    from intellisports.services import pressure_odds_protocol

    try:
        pressure_odds_protocol.register(db, user, datetime.now(UTC))
    except obs_service.ObservationError as error:
        fail(status.HTTP_409_CONFLICT, error.code, error.message)
    return _view(db, obs_service.get(db, user.id))


@router.post("/line-value")
def register_line_value(user: UserDep, db: DbDep) -> ObservationView:
    """Registra o protocolo do valor dos cartões contra a Pinnacle (congelado, soma 1 no N)."""
    from intellisports.services import line_value_protocol

    try:
        line_value_protocol.register(db, user, datetime.now(UTC))
    except obs_service.ObservationError as error:
        fail(status.HTTP_409_CONFLICT, error.code, error.message)
    return _view(db, obs_service.get(db, user.id))


@router.post("/line-value-shots")
def register_line_value_shots(user: UserDep, db: DbDep) -> ObservationView:
    """Registra o protocolo do valor dos chutes no gol contra a Bet365 (congelado, soma 1 no N)."""
    from intellisports.services import line_value_protocol as lvp

    try:
        lvp.register(db, user, datetime.now(UTC), lvp.SHOTS)
    except obs_service.ObservationError as error:
        fail(status.HTTP_409_CONFLICT, error.code, error.message)
    return _view(db, obs_service.get(db, user.id))


@router.post("/line-value-team-corners")
def register_line_value_team_corners(user: UserDep, db: DbDep) -> ObservationView:
    """Registra o protocolo do valor dos escanteios por time contra a Pinnacle (congelado, soma 1 no N)."""
    from intellisports.services import line_value_protocol as lvp

    try:
        lvp.register(db, user, datetime.now(UTC), lvp.TEAM_CORNERS)
    except obs_service.ObservationError as error:
        fail(status.HTTP_409_CONFLICT, error.code, error.message)
    return _view(db, obs_service.get(db, user.id))


@router.post("/finish")
def finish(user: UserDep, db: DbDep) -> ObservationView:
    obs = _required(db, user)
    try:
        obs_service.finish(db, obs, datetime.now(UTC))
    except obs_service.ObservationError as error:
        fail(status.HTTP_409_CONFLICT, error.code, error.message)
    return _view(db, obs)
