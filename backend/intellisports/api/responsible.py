"""Jogo responsável: pausa voluntária (só pode ser criada ou estendida)."""

import logging
from datetime import datetime

from fastapi import APIRouter, status
from pydantic import BaseModel

from intellisports.api.deps import DbDep, UserDep, fail
from intellisports.models import as_utc, utcnow
from intellisports.services.responsible import MAX_PAUSE_DAYS, MIN_PAUSE_DAYS, PauseError, extend_pause, is_paused

router = APIRouter(prefix="/api/responsible", tags=["responsible"])
logger = logging.getLogger(__name__)


class PauseView(BaseModel):
    paused: bool
    paused_until: datetime | None
    min_days: int = MIN_PAUSE_DAYS
    max_days: int = MAX_PAUSE_DAYS


class PauseRequest(BaseModel):
    days: int


def _view(paused_until: datetime | None) -> PauseView:
    until = as_utc(paused_until) if paused_until else None
    return PauseView(paused=is_paused(until, utcnow()), paused_until=until)


@router.get("/pause")
def get_pause(user: UserDep) -> PauseView:
    return _view(user.paused_until)


@router.post("/pause")
def start_pause(body: PauseRequest, user: UserDep, db: DbDep) -> PauseView:
    """Cria ou estende a pausa. Não há rota para encurtar ou cancelar, de propósito."""
    current = as_utc(user.paused_until) if user.paused_until else None
    try:
        user.paused_until = extend_pause(current, body.days, utcnow())
    except PauseError as error:
        fail(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_pause", str(error))
    db.commit()
    logger.info("pausa voluntária registrada", extra={"user_id": str(user.id), "n": body.days})
    return _view(user.paused_until)
