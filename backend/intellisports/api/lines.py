"""Tela Linhas: projeção do modelo por mercado (cartões, escanteios), histórico dos times e preço da casa (estudo)."""

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, status

from intellisports.api.deps import DbDep, UserDep, fail
from intellisports.services import lines
from intellisports.services.lines import Market

router = APIRouter(prefix="/api/lines", tags=["lines"])


def _market(key: str) -> Market:
    market = lines.MARKETS.get(key)
    if market is None:
        fail(status.HTTP_404_NOT_FOUND, "market_not_found", "Mercado não encontrado.")
    return market


@router.get("/value/board")
def value_board(db: DbDep, _: UserDep) -> list[dict[str, Any]]:
    """Odds de valor: entradas com preço (cartões e escanteios, os dois lados), da maior diferença para a menor."""
    return lines.value_board(db, datetime.now(UTC), min_edge=0.0)


@router.get("/{market}")
def upcoming(market: str, db: DbDep, _: UserDep) -> list[dict[str, Any]]:
    return lines.upcoming(db, _market(market), datetime.now(UTC))


@router.get("/{market}/{match_id}")
def match_view(market: str, match_id: int, db: DbDep, _: UserDep) -> dict[str, Any]:
    view = lines.view(db, _market(market), match_id)
    if view is None:
        fail(status.HTTP_404_NOT_FOUND, "projection_not_found", "Este jogo ainda não tem projeção neste mercado.")
    return view
