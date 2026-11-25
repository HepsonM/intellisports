"""API-Football (API-Sports): jogos ao vivo, eventos e estatísticas (Fase 7).

Testado no plano grátis em 23/11/2026:
- `/fixtures?live=all` (todos os jogos ao vivo) e `/fixtures?id=` (um jogo, com eventos, estatísticas e escalações
  numa só resposta) funcionam na temporada atual; consultas por liga e temporada são recusadas
  ("try from 2022 to 2024");
- os dados chegam com 3 a 7 minutos de atraso, e o minuto anda mais devagar que o relógio;
- cota de 100 requisições por dia (zera às 00:00 UTC) e 10 por minuto.

Cada atualização de um jogo acompanhado custa 1 requisição. O saldo informado pela fonte fica em `source_quotas`, e
o coletor para antes de chegar à reserva.
"""

import difflib
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.models import Match, SourceQuota, Team, TeamAlias, as_utc
from intellisports.services.http import HttpNetworkError, HttpResponse, get_json
from intellisports.services.leagues import LEAGUES
from intellisports.services.team_matching import normalize_name

SOURCE = "api_football"
BASE_URL = "https://v3.football.api-sports.io"
LEAGUE_IDS = {"EPL": 39, "SERIE_A": 135, "LA_LIGA": 140, "BUNDESLIGA": 78, "BRASILEIRAO": 71}
# Competições coletadas pelo plano Pro (`services/live_feed.py`), ids conferidos em 24/11/2026.
FEED_LEAGUE_IDS = {
    **LEAGUE_IDS,
    "UCL": 2,
    "UEL": 3,
    "CHAMPIONSHIP": 40,
    "COPA_DO_BRASIL": 73,
    "LIBERTADORES": 13,
    "BRASILEIRAO_B": 72,
}
QUOTA_RESERVE = 10  # nunca gastar as últimas 10 requisições do dia (plano grátis)
QUOTA_RESERVE_SHARE = 0.05  # nos planos pagos, 5% do dia (375 no Pro)
LINK_WINDOW = timedelta(hours=3)
FINISHED = {"FT", "AET", "PEN", "AWD", "WO"}
CANCELLED = {"PST", "CANC", "ABD", "SUSP", "INT"}

# Estatísticas guardadas, com o nome que a fonte usa.
STAT_KEYS = {
    "Shots on Goal": "shots_on",
    "Shots off Goal": "shots_off",
    "Total Shots": "shots",
    "Blocked Shots": "shots_blocked",
    "Shots insidebox": "shots_in_box",
    "Shots outsidebox": "shots_out_box",
    "Corner Kicks": "corners",
    "Ball Possession": "possession",
    "Fouls": "fouls",
    "Yellow Cards": "yellow",
    "Red Cards": "red",
    "Goalkeeper Saves": "saves",
    "expected_goals": "xg",
}


class ApiFootballError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class FixtureEvent:
    minute: int
    extra: int
    side: str
    type: str
    detail: str
    player: str


@dataclass(frozen=True)
class FixtureState:
    fixture_id: int
    league_id: int
    kickoff_utc: datetime
    status: str
    minute: int
    extra: int | None
    home: str
    away: str
    home_goals: int
    away_goals: int
    stats: dict[str, dict[str, float]] = field(default_factory=dict)
    events: list[FixtureEvent] = field(default_factory=list)
    season: int = 0  # ano de início da temporada na fonte (2026 = 2026/27 na Europa)


def _number(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, int | float):
        return float(value)
    text = str(value).strip().rstrip("%")
    try:
        return float(text)
    except ValueError:
        return None


def parse_fixture(item: dict[str, Any]) -> FixtureState:
    fixture, teams, goals = item.get("fixture") or {}, item.get("teams") or {}, item.get("goals") or {}
    status = fixture.get("status") or {}
    home_id = (teams.get("home") or {}).get("id")
    stats: dict[str, dict[str, float]] = {}
    for block in item.get("statistics") or []:
        side = "home" if (block.get("team") or {}).get("id") == home_id else "away"
        values = {}
        for entry in block.get("statistics") or []:
            key = STAT_KEYS.get(str(entry.get("type")))
            number = _number(entry.get("value"))
            if key is not None:
                values[key] = number if number is not None else 0.0
        stats[side] = values
    events = []
    for e in item.get("events") or []:
        time = e.get("time") or {}
        events.append(
            FixtureEvent(
                minute=int(time.get("elapsed") or 0),
                extra=int(time.get("extra") or 0),
                side="home" if (e.get("team") or {}).get("id") == home_id else "away",
                type=str(e.get("type") or "")[:12],
                detail=str(e.get("detail") or "")[:60],
                player=str((e.get("player") or {}).get("name") or "")[:120],
            )
        )
    timestamp = fixture.get("timestamp")
    return FixtureState(
        fixture_id=int(fixture.get("id") or 0),
        league_id=int((item.get("league") or {}).get("id") or 0),
        kickoff_utc=datetime.fromtimestamp(int(timestamp), UTC) if timestamp else datetime.now(UTC),
        status=str(status.get("short") or ""),
        minute=int(status.get("elapsed") or 0),
        extra=int(status["extra"]) if status.get("extra") else None,
        home=str((teams.get("home") or {}).get("name") or ""),
        away=str((teams.get("away") or {}).get("name") or ""),
        home_goals=int(goals.get("home") or 0),
        away_goals=int(goals.get("away") or 0),
        stats=stats,
        events=events,
        season=int((item.get("league") or {}).get("season") or 0),
    )


def record_quota(db: Session, response: HttpResponse, now: datetime) -> None:
    remaining = response.headers.get("x-ratelimit-requests-remaining")
    limit = response.headers.get("x-ratelimit-requests-limit")
    row = db.get(SourceQuota, SOURCE) or SourceQuota(source=SOURCE)
    if remaining is not None:
        try:
            row.remaining = int(remaining)
            row.limit_day = int(limit) if limit else row.limit_day
        except ValueError:
            pass
    row.updated_at = now
    db.merge(row)


def quota_left(db: Session, now: datetime) -> int | None:
    """Saldo conhecido de hoje. A cota zera às 00:00 UTC: um saldo gravado ontem não vale mais."""
    row = db.get(SourceQuota, SOURCE)
    if row is None or row.remaining is None:
        return None
    if as_utc(row.updated_at).date() < now.astimezone(UTC).date():
        return None
    return row.remaining


FREE_DAILY_LIMIT = 100


PLAN_INFO_MAX_AGE = timedelta(hours=12)


def paid_plan(db: Session, now: datetime | None = None) -> bool | None:
    """O plano é pago? Pelo limite diário que a fonte informa nas respostas. None se não houve resposta nas últimas
    12 horas: o plano pode ter mudado (assinatura nova ou vencida), e a próxima resposta da fonte diz qual é."""
    row = db.get(SourceQuota, SOURCE)
    if row is None or not row.limit_day or row.updated_at is None:
        return None
    if (now or datetime.now(UTC)) - as_utc(row.updated_at) > PLAN_INFO_MAX_AGE:
        return None
    return row.limit_day > FREE_DAILY_LIMIT


def quota_reserve(db: Session) -> int:
    row = db.get(SourceQuota, SOURCE)
    limit = row.limit_day if row is not None and row.limit_day else 0
    return max(QUOTA_RESERVE, int(limit * QUOTA_RESERVE_SHARE))


def call(
    db: Session, api_key: str, path: str, now: datetime, fetch: Callable[..., HttpResponse] = get_json
) -> list[dict[str, Any]]:
    left = quota_left(db, now)
    if left is not None and left <= quota_reserve(db):
        raise ApiFootballError("quota_reserve")
    try:
        response = fetch(f"{BASE_URL}{path}", headers={"x-apisports-key": api_key})
    except HttpNetworkError:
        raise ApiFootballError("network") from None
    record_quota(db, response, now)
    db.commit()
    if response.status == 429:
        raise ApiFootballError("rate_limited")
    if response.status != 200 or not isinstance(response.body, dict):
        raise ApiFootballError("unknown")
    errors = response.body.get("errors")
    if errors:
        text = str(errors).lower()
        if "plan" in text or "season" in text:
            raise ApiFootballError("plan")
        if "request" in text or "limit" in text:
            raise ApiFootballError("quota_exhausted")
        if "token" in text or "key" in text:
            raise ApiFootballError("invalid_key")
        raise ApiFootballError("unknown")
    items = response.body.get("response")
    return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []


def fetch_fixture(
    db: Session, api_key: str, fixture_id: int, now: datetime, fetch: Callable[..., HttpResponse] = get_json
) -> FixtureState | None:
    items = call(db, api_key, f"/fixtures?id={fixture_id}", now, fetch)
    return parse_fixture(items[0]) if items else None


def _similarity(name: str, candidates: set[str]) -> float:
    target = normalize_name(name)
    return max((difflib.SequenceMatcher(None, target, normalize_name(c)).ratio() for c in candidates), default=0.0)


def link_live_fixture(
    db: Session, match: Match, api_key: str, now: datetime, fetch: Callable[..., HttpResponse] = get_json
) -> int | None:
    """Acha o jogo entre os que estão ao vivo agora (1 requisição) e grava o id e os apelidos dos times."""
    if match.api_football_id:
        return match.api_football_id
    league = LEAGUES.get(match.league)
    league_id = LEAGUE_IDS.get(match.league)
    if league is None or league_id is None:
        return None
    states = [parse_fixture(i) for i in call(db, api_key, "/fixtures?live=all", now, fetch)]
    best: tuple[float, FixtureState] | None = None
    for state in states:
        if state.league_id != league_id or abs(state.kickoff_utc - as_utc(match.kickoff_utc)) > LINK_WINDOW:
            continue
        score = pair_score(db, match, state)
        if best is None or score > best[0]:
            best = (score, state)
    if best is None or best[0] < 0.6:
        return None
    link(db, match, best[1], league.country)
    db.commit()
    return best[1].fixture_id


def team_names(db: Session, team_id: int) -> set[str]:
    team = db.get(Team, team_id)
    names = {team.name} if team else set()
    return names | set(db.scalars(select(TeamAlias.alias).where(TeamAlias.team_id == team_id)))


def pair_score(db: Session, match: Match, state: FixtureState) -> float:
    """Semelhança média dos nomes (0 a 1) entre o jogo do banco e o da fonte."""
    return (
        _similarity(state.home, team_names(db, match.home_team_id))
        + _similarity(state.away, team_names(db, match.away_team_id))
    ) / 2


def link(db: Session, match: Match, state: FixtureState, country: str) -> None:
    """Grava o id do jogo na fonte e os nomes dos times como apelidos (sem commit)."""
    match.api_football_id = state.fixture_id
    for name, team_id in ((state.home, match.home_team_id), (state.away, match.away_team_id)):
        exists = db.scalar(
            select(TeamAlias).where(TeamAlias.source == SOURCE, TeamAlias.country == country, TeamAlias.alias == name)
        )
        if exists is None:
            db.add(TeamAlias(source=SOURCE, country=country, alias=name, team_id=team_id))
    db.flush()
