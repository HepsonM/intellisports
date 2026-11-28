"""Entradas num formato único (estudos, apostas no papel, palpites e regras antigas), com filtros."""

from datetime import date
from typing import Any

from fastapi import APIRouter, Query

from intellisports.api.deps import DbDep, UserDep
from intellisports.services import entries

router = APIRouter(prefix="/api/entries", tags=["entries"])


@router.get("")
def listing(
    db: DbDep,
    user: UserDep,
    origin: str | None = Query(default=None, pattern="^(study|signal|manual|rule)$"),
    status: str | None = Query(default=None, pattern="^(pending|settled|void)$"),
    market: str | None = Query(default=None, max_length=32),
    date_from: date | None = None,
    date_to: date | None = None,
    match_id: int | None = None,
    study: str | None = Query(default=None, max_length=40),
) -> dict[str, Any]:
    """Datas pelo dia do jogo em Brasília (inclusive). Resultado de estudo vem guardado até a regra de parada."""
    return entries.listing(db, user.id, origin, status, market, date_from, date_to, match_id, study)
