"""Observação no papel (Fase 9): começar (congela o protocolo), acompanhar e gerar o relatório final."""

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, status
from pydantic import BaseModel

from intellisports.api.deps import DbDep, UserDep, fail
from intellisports.models import Observation, as_utc
from intellisports.services import health, study_catalog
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


def _studies(db: Any, user_id: Any, now: datetime) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    obs = obs_service.get(db, user_id)
    if obs is None:
        return [], {}
    report = obs_service.report(db, obs, now)
    items = [study_catalog.enrich(i) for i in health.forecast(db, obs_service.progress(report), now)]
    return items, report


@router.get("/studies")
def studies(user: UserDep, db: DbDep) -> dict[str, Any]:
    """Tela Estudos: N de tentativas (e de onde vem) e o andamento de cada protocolo, com a pergunta em leigo, a fase e
    a data prevista. Sem resultado até a regra de parada."""
    from intellisports.evaluation.trials import trial_breakdown, trial_count

    items, _ = _studies(db, user.id, datetime.now(UTC))
    waiting = [i for i in items if not i.get("ready") and i.get("eta") and i["key"] != "observation"]
    nxt = min(waiting, key=lambda i: i["eta"], default=None)
    return {
        "trials_in_n": trial_count(db, user.id),
        "breakdown": trial_breakdown(db, user.id),
        "studies": items,
        "next_answer": {"key": nxt["key"], "name": nxt["question_plain"], "eta": nxt["eta"]} if nxt else None,
    }


@router.get("/studies/{key}")
def study_detail(key: str, user: UserDep, db: DbDep) -> dict[str, Any]:
    """Um estudo: andamento, a coleta dia a dia e a regra lacrada (o protocolo com o lacre). Sem resultado antes da
    regra de parada (o resultado só vem quando o estudo já tem resposta)."""
    from sqlalchemy import select

    from intellisports.models import StudyProgress

    items, report = _studies(db, user.id, datetime.now(UTC))
    item = next((i for i in items if i["key"] == key), None)
    if item is None:
        fail(status.HTTP_404_NOT_FOUND, "not_found", "Estudo não encontrado.")
    section = report.get(key) or {}
    days = db.scalars(select(StudyProgress).where(StudyProgress.key == key).order_by(StudyProgress.day)).all()
    return {
        **item,
        "protocol": section.get("protocol") or {},
        "protocol_hash": section.get("protocol_hash"),
        "registered_at": section.get("registered_at"),
        "result": section.get("result") if item.get("ready") else None,
        "progress": [{"day": d.day.isoformat(), "done": d.done, "unit": d.unit, "target": d.target} for d in days],
    }


@router.get("/history")
def tested(user: UserDep, db: DbDep) -> dict[str, Any]:
    """O que já foi testado: veredito e lição de cada teste, os estudos que chegaram à resposta e as regras ao vivo
    arquivadas."""
    out = study_catalog.history(db, user.id)
    items, _ = _studies(db, user.id, datetime.now(UTC))
    labels = {"approved": "aprovado", "rejected": "reprovado", "inconclusive": "inconclusivo"}
    for item in items:
        if item.get("ready") and item.get("verdict"):
            out["items"].append(
                {
                    "id": f"study:{item['key']}",
                    "name": item["question_plain"],
                    "kind": "study",
                    "tested_at": item.get("registered_at") or "",
                    "verdict": labels.get(item["verdict"], item["verdict"]),
                    "counts_in_n": True,
                    "lesson": item.get("verdict_summary"),
                    "href": item["detail_href"],
                }
            )
    return out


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
