"""Bancas fictícias por estratégia: ranking da temporada e "zerar" (nova temporada, sem apagar a anterior)."""

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from intellisports.api.deps import DbDep, SettingsDep, UserDep, fail
from intellisports.services import strategies, strategy_review

router = APIRouter(prefix="/api/strategies", tags=["strategies"])


class Decision(BaseModel):
    approve: bool


class NewSeason(BaseModel):
    note: str | None = Field(default=None, max_length=200)


@router.get("")
def ranking(db: DbDep, user: UserDep, season: int | None = None, all_time: bool = False) -> dict[str, Any]:
    """Temporada atual por padrão; `season` escolhe uma anterior; `all_time` soma o histórico inteiro."""
    return strategies.ranking(db, user.id, datetime.now(UTC), season, all_time)


@router.post("/season")
def new_season(body: NewSeason, db: DbDep, user: UserDep) -> dict[str, Any]:
    strategies.new_season(db, datetime.now(UTC), body.note)
    return strategies.ranking(db, user.id, datetime.now(UTC))


@router.get("/review")
def review_view(db: DbDep, user: UserDep) -> dict[str, Any]:
    """Revisão das estratégias: corte automático, revisões dos analistas e propostas."""
    return strategy_review.view(db, user.id)


@router.post("/review/{key}/run")
def review_now(key: str, db: DbDep, user: UserDep, settings: SettingsDep) -> dict[str, Any]:
    """Revisão sob pedido (gasta um texto do Claude, dentro do orçamento mensal)."""
    unit = strategy_review.find_unit(db, user.id, key)
    if unit is None or not unit.rows:
        fail(status.HTTP_404_NOT_FOUND, "not_found", "Estratégia sem entradas decididas.")
    strategy_review.review(db, settings, user.id, unit, "manual", datetime.now(UTC))
    return strategy_review.view(db, user.id)


@router.post("/reviews/{review_id}/proposals/{index}")
def decide(review_id: int, index: int, body: Decision, db: DbDep, user: UserDep) -> dict[str, Any]:
    try:
        strategy_review.decide(db, user, review_id, index, body.approve, datetime.now(UTC))
    except strategy_review.ReviewError as error:
        fail(status.HTTP_409_CONFLICT if error.code == "decided" else status.HTTP_404_NOT_FOUND, error.code,
             error.message)  # fmt: skip
    return strategy_review.view(db, user.id)


@router.post("/review/{key}/restore")
def restore(key: str, db: DbDep, user: UserDep) -> dict[str, Any]:
    try:
        strategy_review.restore(db, user, key, datetime.now(UTC))
    except strategy_review.ReviewError as error:
        fail(status.HTTP_404_NOT_FOUND, error.code, error.message)
    return strategy_review.view(db, user.id)
