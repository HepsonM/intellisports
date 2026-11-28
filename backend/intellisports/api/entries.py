"""Entradas num formato único (estudos, diário pré-live, apostas no papel, palpites e regras antigas), com filtros."""

from datetime import UTC, date, datetime
from typing import Any

from fastapi import APIRouter, Query

from intellisports.api.deps import DbDep, UserDep
from intellisports.services import calibration, entries, games, prelive_journal

router = APIRouter(prefix="/api/entries", tags=["entries"])


@router.get("")
def listing(
    db: DbDep,
    user: UserDep,
    origin: str | None = Query(default=None, pattern="^(study|journal|multiple|signal|manual|rule)$"),
    status: str | None = Query(default=None, pattern="^(pending|settled|void)$"),
    market: str | None = Query(default=None, max_length=32),
    date_from: date | None = None,
    date_to: date | None = None,
    match_id: int | None = None,
    study: str | None = Query(default=None, max_length=40),
    moment: str | None = Query(default=None, pattern="^(pre|live)$"),
    family: str | None = Query(default=None, max_length=20),
) -> dict[str, Any]:
    """Datas pelo dia do jogo em Brasília (inclusive). Filtros por tipo (origem), momento e família de mercado."""
    return entries.listing(db, user.id, origin, status, market, date_from, date_to, match_id, study, moment, family)


@router.get("/now")
def entries_now(db: DbDep, user: UserDep) -> dict[str, Any]:
    """Entradas de agora: jogos rolando, das próximas 12 h e encerrados nas últimas 3 h, com as entradas de cada um."""
    return games.now_view(db, user.id, datetime.now(UTC))


@router.get("/journal/evaluation")
def journal_evaluation(db: DbDep, _: UserDep) -> dict[str, Any]:
    """Avaliação do diário pré-live por mercado: acerto × chance do modelo e da casa, ROI, p e CLV."""
    return prelive_journal.evaluation(db)


@router.get("/journal/calibration")
def journal_calibration(db: DbDep, _: UserDep) -> list[dict[str, Any]]:
    """Calibração contínua por mercado: previsões registradas e liquidadas, médias, Brier e correção em vigor."""
    return calibration.report(db)
