"""Tela Dados: cobertura do histórico e margem medida das casas."""

from fastapi import APIRouter
from pydantic import BaseModel

from intellisports.api.deps import DbDep, UserDep
from intellisports.services import data_quality

router = APIRouter(prefix="/api/data", tags=["data"])


class SeasonCoverageView(BaseModel):
    league: str
    season: str
    matches: int
    with_time: int
    with_stats: int
    with_xg: int
    closing_1x2: dict[str, int]


class MarginView(BaseModel):
    league: str
    market: str
    bookmaker: str
    phase: str
    mean_margin: float
    markets: int


class SourceCheckView(BaseModel):
    league: str
    reference: str
    matches: int
    mean_abs_diff: float
    mean_home_diff: float
    pinnacle_margin: float


@router.get("/source-check")
def get_source_check(user: UserDep, db: DbDep) -> list[SourceCheckView]:
    return [SourceCheckView(**vars(row)) for row in data_quality.source_check(db)]


@router.get("/coverage")
def get_coverage(user: UserDep, db: DbDep) -> list[SeasonCoverageView]:
    return [SeasonCoverageView(**vars(row)) for row in data_quality.coverage(db)]


@router.get("/margins")
def get_margins(user: UserDep, db: DbDep, season_from: str | None = None) -> list[MarginView]:
    return [MarginView(**vars(row)) for row in data_quality.margins(db, season_from)]
