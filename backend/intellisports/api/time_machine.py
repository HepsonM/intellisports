"""Máquina do tempo (pré-live): explorar condições no histórico e validar uma vez nas temporadas reservadas."""

import uuid
from typing import Any

from fastapi import APIRouter

from intellisports.api.deps import DbDep, SettingsDep, UserDep, _session_factory, fail
from intellisports.evaluation.trials import TrialError, trial_count
from intellisports.services import time_machine as tm

router = APIRouter(prefix="/api/time-machine", tags=["time-machine"])


@router.get("")
def overview(db: DbDep, user: UserDep) -> dict[str, Any]:
    return tm.overview(db, user.id)


@router.get("/{tm_id}")
def detail(tm_id: uuid.UUID, db: DbDep, user: UserDep) -> dict[str, Any]:
    item = tm.detail(db, user.id, tm_id)
    if item is None:
        fail(404, "not_found", "Estratégia não encontrada.")
    return item


@router.post("/explore")
def explore(body: tm.Conditions, db: DbDep, settings: SettingsDep, user: UserDep) -> dict[str, Any]:
    try:
        row, run = tm.explore(db, user.id, body)
    except TrialError as error:
        fail(409, error.code, error.message)
    if run is not None:
        tm.run_in_background(_session_factory(settings.database_url.get_secret_value()), row.id, run.id)
    return {"id": str(row.id), "started": run is not None, "trials_in_n": trial_count(db, user.id)}


@router.post("/{tm_id}/validate")
def validate(tm_id: uuid.UUID, db: DbDep, settings: SettingsDep, user: UserDep) -> dict[str, Any]:
    try:
        row, run = tm.validate(db, user.id, tm_id)
    except tm.TimeMachineError as error:
        fail(404 if error.code == "not_found" else 409, error.code, error.message)
    except TrialError as error:
        fail(409, error.code, error.message)
    tm.run_in_background(_session_factory(settings.database_url.get_secret_value()), row.id, run.id)
    return {"id": str(row.id), "started": True, "trials_in_n": trial_count(db, user.id)}
