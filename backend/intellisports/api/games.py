"""Jogos de hoje (dia de futebol, 06:00 às 05:59 de Brasília) e a fonte única de famílias e tipos de entrada."""

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter

from intellisports.api.deps import DbDep, UserDep
from intellisports.domain.markets import taxonomy
from intellisports.services import today_board

router = APIRouter(prefix="/api", tags=["games"])


@router.get("/games/today")
def games_today(db: DbDep, user: UserDep) -> dict[str, Any]:
    return today_board.view(db, user.id, datetime.now(UTC))


@router.get("/taxonomy")
def get_taxonomy(_: UserDep) -> dict[str, Any]:
    return taxonomy()
