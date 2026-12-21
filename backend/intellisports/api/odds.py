"""Fotos de odds atuais (The Odds API) dos jogos dos próximos dias e a coleta por liga."""

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import aliased

from intellisports.api.deps import DbDep, SettingsDep, UserDep, fail
from intellisports.models import Match, Team, as_utc
from intellisports.risk_limits import MAX_ODDS_AGE_MINUTES
from intellisports.services import slow_book_board
from intellisports.services import the_odds_api as toa
from intellisports.services.credentials import MissingCredentialError, load_secret
from intellisports.services.leagues import LEAGUES

router = APIRouter(prefix="/api/odds", tags=["odds"])

_ERRORS = {
    "invalid_key": "A The Odds API recusou a chave. Confira em Configurações > Conexões.",
    "quota_exhausted": "Os créditos do mês da The Odds API acabaram. Eles renovam no próximo ciclo do plano.",
    "rate_limited": "Muitas requisições em pouco tempo. Tente de novo em um minuto.",
    "network": "Não foi possível falar com a The Odds API. Verifique a internet.",
    "unexpected_response": "A The Odds API respondeu num formato inesperado. Tente mais tarde.",
    "unknown": "A The Odds API devolveu um erro inesperado. Tente mais tarde.",
    "reserve_reached": (
        f"O saldo de créditos chegou à reserva de {toa.CREDIT_RESERVE}. A reserva existe para não ficar sem odds no "
        "fim do mês; a coleta volta quando o plano renovar."
    ),
    "too_soon": (
        f"Esta liga foi atualizada há menos de {int(toa.MIN_INTERVAL_PER_LEAGUE.total_seconds() // 60)} minutos. "
        "Cada coleta gasta créditos."
    ),
    "unsupported_league": "Liga sem odds ao vivo nesta fonte.",
}


class MarketPrices(BaseModel):
    bookmaker: str
    market: str
    line: float
    prices: dict[str, float]


class MatchOdds(BaseModel):
    match_id: int
    league: str
    matchday: int | None
    kickoff_utc: datetime
    home: str
    away: str
    captured_at: datetime | None
    fresh: bool
    markets: list[MarketPrices]


class LeagueUsage(BaseModel):
    league: str
    last_captured_at: datetime | None
    events: int | None
    linked: int | None
    unmatched: list[str]


class UpcomingOdds(BaseModel):
    credits_remaining: int | None
    credit_reserve: int = toa.CREDIT_RESERVE
    credits_per_refresh: int = toa.CREDITS_PER_CALL
    odds_max_age_minutes: int = MAX_ODDS_AGE_MINUTES
    leagues: list[LeagueUsage]
    matches: list[MatchOdds]


class RefreshBody(BaseModel):
    league: str


class RefreshView(BaseModel):
    league: str
    events: int
    linked: int
    quotes: int
    unmatched: list[str]
    credits_used: int | None
    credits_remaining: int | None


@router.get("/upcoming")
def upcoming(user: UserDep, db: DbDep, days: int = Query(default=7, ge=1, le=14)) -> UpcomingOdds:
    now = datetime.now(UTC)
    home, away = aliased(Team), aliased(Team)
    rows = db.execute(
        select(Match, home.name, away.name)
        .join(home, home.id == Match.home_team_id)
        .join(away, away.id == Match.away_team_id)
        .where(
            Match.league.in_(list(LEAGUES)),
            Match.status == "scheduled",
            Match.kickoff_utc > now,
            Match.kickoff_utc <= now + timedelta(days=days),
        )
        .order_by(Match.kickoff_utc, Match.league)
    ).all()
    matches = []
    for match, home_name, away_name in rows:
        snapshot = toa.latest_book(db, match.id)
        captured_at, book = snapshot if snapshot else (None, {})
        matches.append(
            MatchOdds(
                match_id=match.id,
                league=match.league,
                matchday=match.matchday,
                kickoff_utc=as_utc(match.kickoff_utc),
                home=home_name,
                away=away_name,
                captured_at=captured_at,
                fresh=captured_at is not None and now - captured_at <= timedelta(minutes=MAX_ODDS_AGE_MINUTES),
                markets=[
                    MarketPrices(bookmaker=b, market=m, line=line, prices=prices)
                    for (b, m, line), prices in sorted(book.items())
                ],
            )
        )
    leagues = []
    for league_id in LEAGUES:
        run = toa.last_run(db, league_id)
        leagues.append(
            LeagueUsage(
                league=league_id,
                last_captured_at=as_utc(run.captured_at) if run else None,
                events=run.events if run else None,
                linked=run.linked if run else None,
                unmatched=list(run.unmatched or []) if run else [],
            )
        )
    return UpcomingOdds(credits_remaining=toa.credits_remaining(db), leagues=leagues, matches=matches)


@router.get("/slow-book")
def slow_book(user: UserDep, db: DbDep) -> dict[str, Any]:
    """Próximos jogos (48 h) em que uma casa comum paga acima do preço justo da Pinnacle (só descreve preços)."""
    return slow_book_board.board(db, user.id, datetime.now(UTC))


@router.post("/refresh")
def refresh(body: RefreshBody, user: UserDep, db: DbDep, settings: SettingsDep) -> RefreshView:
    league = LEAGUES.get(body.league)
    if league is None:
        fail(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_league", "Liga inválida.")
    try:
        api_key = load_secret(db, settings, toa.SOURCE, user.id)
    except MissingCredentialError:
        fail(status.HTTP_409_CONFLICT, "not_configured", "Cadastre a chave da The Odds API em Conexões.")
    try:
        summary = toa.snapshot_league(db, league, api_key, datetime.now(UTC))
    except toa.TheOddsApiError as error:
        code = status.HTTP_429_TOO_MANY_REQUESTS if error.code in ("too_soon", "reserve_reached") else 502
        fail(code, error.code, _ERRORS.get(error.code, _ERRORS["unknown"]))
    return RefreshView(
        league=summary.league,
        events=summary.events,
        linked=summary.linked,
        quotes=summary.quotes,
        unmatched=summary.unmatched,
        credits_used=summary.credits_used,
        credits_remaining=summary.credits_remaining,
    )
