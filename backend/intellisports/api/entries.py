"""Entradas num formato único (estudos, diário pré-live, apostas no papel, palpites e regras antigas), com filtros."""

from datetime import date
from typing import Any

from fastapi import APIRouter, Query

from intellisports.api.deps import DbDep, UserDep
from intellisports.services import calibration, entries, prelive_journal

router = APIRouter(prefix="/api/entries", tags=["entries"])


@router.get("")
def listing(
    db: DbDep,
    user: UserDep,
    origin: str | None = Query(default=None, pattern="^(study|journal|signal|manual|rule)$"),
    status: str | None = Query(default=None, pattern="^(pending|settled|void)$"),
    market: str | None = Query(default=None, max_length=32),
    date_from: date | None = None,
    date_to: date | None = None,
    match_id: int | None = None,
    study: str | None = Query(default=None, max_length=40),
) -> dict[str, Any]:
    """Datas pelo dia do jogo em Brasília (inclusive). Resultado de estudo vem guardado até a regra de parada."""
    return entries.listing(db, user.id, origin, status, market, date_from, date_to, match_id, study)


@router.get("/journal/evaluation")
def journal_evaluation(db: DbDep, _: UserDep) -> dict[str, Any]:
    """Avaliação do diário pré-live por mercado: acerto × chance do modelo e da casa, ROI, p e CLV."""
    return prelive_journal.evaluation(db)


@router.get("/journal/calibration")
def journal_calibration(db: DbDep, _: UserDep) -> list[dict[str, Any]]:
    """Calibração contínua por mercado: previsões registradas e liquidadas, médias, Brier e correção em vigor."""
    return calibration.report(db)
