"""Tela Linhas: projeção do modelo de cartões, histórico dos times e preço da casa (estudo; nada vira sinal)."""

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, status

from intellisports.api.deps import DbDep, UserDep, fail
from intellisports.services import card_lines

router = APIRouter(prefix="/api/lines", tags=["lines"])


@router.get("/cards")
def cards_upcoming(db: DbDep, _: UserDep) -> list[dict[str, Any]]:
    return card_lines.upcoming(db, datetime.now(UTC))


@router.get("/cards/{match_id}")
def cards_match(match_id: int, db: DbDep, _: UserDep) -> dict[str, Any]:
    view = card_lines.view(db, match_id)
    if view is None:
        fail(status.HTTP_404_NOT_FOUND, "projection_not_found", "Este jogo ainda não tem projeção de cartões.")
    return view
