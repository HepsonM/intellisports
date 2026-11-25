"""Jogos do dia e dos próximos dias (calendário do football-data.org) e a atualização do calendário."""

import time
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import aliased

from intellisports.api.deps import DbDep, SettingsDep, UserDep, fail
from intellisports.models import Match, Team
from intellisports.services import football_data_org as fdorg
from intellisports.services import frequencies as freq
from intellisports.services.credentials import MissingCredentialError, load_secret
from intellisports.services.leagues import LEAGUES

router = APIRouter(prefix="/api/fixtures", tags=["fixtures"])

BRASILIA = ZoneInfo("America/Sao_Paulo")

_SYNC_ERRORS = {
    "invalid_key": "O football-data.org recusou o token. Confira em Configurações > Conexões.",
    "rate_limited": "Limite de requisições do football-data.org atingido. Tente de novo em um minuto.",
    "network": "Não foi possível falar com o football-data.org. Verifique a internet.",
    "unexpected_response": "O football-data.org respondeu num formato inesperado. Tente mais tarde.",
    "unknown": "O football-data.org devolveu um erro inesperado. Tente mais tarde.",
}


class FixtureView(BaseModel):
    id: int
    league: str
    season: str
    matchday: int | None
    kickoff_utc: datetime
    status: str
    home: str
    away: str
    home_goals: int | None
    away_goals: int | None


class FixturesResponse(BaseModel):
    last_sync_at: datetime | None
    window_start: datetime
    window_end: datetime
    fixtures: list[FixtureView]


class SyncLeagueView(BaseModel):
    league: str
    season: str
    fixtures: int
    created: int
    updated: int
    unmatched_teams: list[str]


def day_window(now: datetime, days: int) -> tuple[datetime, datetime]:
    """Do início do dia de hoje, no horário de Brasília, até o fim do último dia pedido."""
    start = now.astimezone(BRASILIA).replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=days)
    return start.astimezone(UTC), end.astimezone(UTC)


@router.get("")
def list_fixtures(user: UserDep, db: DbDep, days: int = Query(default=3, ge=1, le=14)) -> FixturesResponse:
    start, end = day_window(datetime.now(BRASILIA), days)
    home, away = aliased(Team), aliased(Team)
    rows = db.execute(
        select(Match, home.name, away.name)
        .join(home, home.id == Match.home_team_id)
        .join(away, away.id == Match.away_team_id)
        .where(Match.kickoff_utc >= start, Match.kickoff_utc < end, Match.status != "cancelled")
        .order_by(Match.kickoff_utc, Match.league)
    ).all()
    return FixturesResponse(
        last_sync_at=fdorg.last_sync_at(db),
        window_start=start,
        window_end=end,
        fixtures=[
            FixtureView(
                id=m.id,
                league=m.league,
                season=m.season,
                matchday=m.matchday,
                kickoff_utc=m.kickoff_utc,
                status=m.status,
                home=home_name,
                away=away_name,
                home_goals=m.home_goals,
                away_goals=m.away_goals,
            )
            for m, home_name, away_name in rows
        ],
    )


@router.post("/sync")
def sync_fixtures(user: UserDep, db: DbDep, settings: SettingsDep) -> list[SyncLeagueView]:
    last = fdorg.last_sync_at(db)
    if last is not None and datetime.now(BRASILIA) - last < fdorg.MIN_INTERVAL_BETWEEN_SYNCS:
        minutes = int(fdorg.MIN_INTERVAL_BETWEEN_SYNCS.total_seconds() // 60)
        fail(
            status.HTTP_429_TOO_MANY_REQUESTS, "too_soon", f"O calendário foi atualizado há menos de {minutes} minutos."
        )
    try:
        token = load_secret(db, settings, fdorg.SOURCE, user.id)
    except MissingCredentialError:
        fail(status.HTTP_409_CONFLICT, "not_configured", "Cadastre o token do football-data.org em Conexões.")
    try:
        summaries = fdorg.sync_all(db, LEAGUES.values(), token, time.sleep)
    except fdorg.FootballDataOrgError as error:
        fail(status.HTTP_502_BAD_GATEWAY, error.code, _SYNC_ERRORS.get(error.code, _SYNC_ERRORS["unknown"]))
    return [
        SyncLeagueView(
            league=s.league,
            season=s.season,
            fixtures=s.fixtures,
            created=s.created,
            updated=s.updated,
            unmatched_teams=list(s.unmatched_teams),
        )
        for s in summaries
    ]


# --- Tabela de frequências ("Jogos · Gols") ------------------------------------------------------------------------


class CellView(BaseModel):
    market: str
    hits: int
    n: int
    frequency: float | None
    fair_odd: float | None
    margin: float | None
    market_probability: float | None
    market_odd: float | None
    difference: float | None


class FrequencyRow(BaseModel):
    match_id: int
    league: str
    kickoff_utc: datetime
    status: str
    home: str
    away: str
    home_goals: int | None
    away_goals: int | None
    home_games: int
    away_games: int
    cells: list[CellView]


class LeagueAverageView(BaseModel):
    league: str
    season: str
    games: int
    goals_per_game: float | None
    over_2_5: float | None


class FrequencyTable(BaseModel):
    date: str
    markets: dict[str, str]
    games_per_side: int
    matches: list[FrequencyRow]
    leagues: list[LeagueAverageView]


@router.get("/frequencies")
def frequencies(user: UserDep, db: DbDep, date: str | None = Query(default=None)) -> FrequencyTable:
    """Jogos de um dia (horário de Brasília) com a frequência de cada mercado nos últimos jogos dos dois times."""
    try:
        day = datetime.fromisoformat(date).replace(tzinfo=BRASILIA) if date else datetime.now(BRASILIA)
    except ValueError:
        fail(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_date", "Data inválida (use AAAA-MM-DD).")
    start, end = day_window(day, 1)
    rows, leagues = freq.table(db, start, end)
    return FrequencyTable(
        date=start.astimezone(BRASILIA).date().isoformat(),
        markets=freq.MARKET_LABELS,
        games_per_side=freq.GAMES_PER_SIDE,
        matches=[
            FrequencyRow(
                match_id=r.match_id,
                league=r.league,
                kickoff_utc=r.kickoff_utc,
                status=r.status,
                home=r.home,
                away=r.away,
                home_goals=r.home_goals,
                away_goals=r.away_goals,
                home_games=r.home_games,
                away_games=r.away_games,
                cells=[CellView(**c.__dict__) for c in r.cells],
            )
            for r in rows
        ],
        leagues=[LeagueAverageView(**a.__dict__) for a in leagues],
    )
