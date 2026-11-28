"""Bancas fictícias por estratégia: ranking da temporada e "zerar" (nova temporada, sem apagar a anterior)."""

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from intellisports.api.deps import DbDep, UserDep
from intellisports.services import strategies

router = APIRouter(prefix="/api/strategies", tags=["strategies"])


class NewSeason(BaseModel):
    note: str | None = Field(default=None, max_length=200)


@router.get("")
def ranking(db: DbDep, user: UserDep) -> dict[str, Any]:
    return strategies.ranking(db, user.id, datetime.now(UTC))


@router.post("/season")
def new_season(body: NewSeason, db: DbDep, user: UserDep) -> dict[str, Any]:
    strategies.new_season(db, datetime.now(UTC), body.note)
    return strategies.ranking(db, user.id, datetime.now(UTC))
