"""Calendário da temporada atual pelo football-data.org (plano grátis: 10 requisições por minuto, sem odds).

O football-data.co.uk só traz jogos já disputados; daqui vêm os jogos futuros, o horário em UTC e a rodada.
Os nomes dos times diferem entre as fontes ("Arsenal FC" × "Arsenal"); o pareamento está em `team_matching`.
"""

import hashlib
import json
from collections.abc import Callable, Hashable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.models import DataImport, Match
from intellisports.services.http import HttpNetworkError, HttpResponse, get_json
from intellisports.services.leagues import League, europe_season_label
from intellisports.services.team_matching import SourceGame, as_utc, known_matches
from intellisports.services.team_matching import resolve_teams as resolve_teams_shared

SOURCE = "football_data_org"
BASE_URL = "https://api.football-data.org/v4"

STATUS_MAP = {
    "FINISHED": "finished",
    "AWARDED": "finished",
    "SCHEDULED": "scheduled",
    "TIMED": "scheduled",
    "IN_PLAY": "live",
    "PAUSED": "live",
    "LIVE": "live",
    "POSTPONED": "postponed",
    "SUSPENDED": "postponed",
    "CANCELLED": "cancelled",
}
# Ordem de gravação: um jogo cancelado e a remarcação dele têm os mesmos times; a remarcação vence.
_STATUS_ORDER = {"cancelled": 0, "postponed": 1, "scheduled": 2, "live": 3, "finished": 4}

# Jogos remarcados mudam de horário entre as fontes; o placar igual garante que é o mesmo jogo.
VOTE_WINDOW = timedelta(hours=36)


class FootballDataOrgError(Exception):
    """Falha ao consultar a fonte. `code` vai para a tela traduzido; o texto da fonte nunca é repassado."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class OrgTeam:
    id: int
    name: str


@dataclass(frozen=True)
class Fixture:
    id: int
    kickoff_utc: datetime
    status: str
    matchday: int | None
    home: OrgTeam
    away: OrgTeam
    home_goals: int | None
    away_goals: int | None
    home_goals_ht: int | None
    away_goals_ht: int | None


@dataclass(frozen=True)
class SyncSummary:
    league: str
    season: str
    fixtures: int
    created: int
    updated: int
    unmatched_teams: tuple[str, ...]


# --- leitura da resposta -------------------------------------------------------------------------------------------


def _int_or_none(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def season_label(league: League, body: object) -> str:
    filters = body.get("filters") if isinstance(body, dict) else None
    year = filters.get("season") if isinstance(filters, dict) else None
    if not isinstance(year, str | int) or not str(year).isdigit():
        raise FootballDataOrgError("unexpected_response")
    return str(year) if league.calendar == "year" else europe_season_label(int(year))


def parse_matches(body: object) -> list[Fixture]:
    if not isinstance(body, dict) or not isinstance(body.get("matches"), list):
        raise FootballDataOrgError("unexpected_response")
    fixtures: list[Fixture] = []
    for item in body["matches"]:
        try:
            score = item.get("score") or {}
            full, half = score.get("fullTime") or {}, score.get("halfTime") or {}
            status = STATUS_MAP.get(str(item["status"]))
            if status is None:
                continue
            fixtures.append(
                Fixture(
                    id=int(item["id"]),
                    kickoff_utc=datetime.fromisoformat(str(item["utcDate"]).replace("Z", "+00:00")),
                    status=status,
                    matchday=_int_or_none(item.get("matchday")),
                    home=OrgTeam(int(item["homeTeam"]["id"]), str(item["homeTeam"]["name"])),
                    away=OrgTeam(int(item["awayTeam"]["id"]), str(item["awayTeam"]["name"])),
                    home_goals=_int_or_none(full.get("home")),
                    away_goals=_int_or_none(full.get("away")),
                    home_goals_ht=_int_or_none(half.get("home")),
                    away_goals_ht=_int_or_none(half.get("away")),
                )
            )
        except (KeyError, TypeError, ValueError, AttributeError):
            # Jogo sem times definidos (ex.: mata-mata a definir) ou registro incompleto: fica de fora.
            continue
    return fixtures


# --- pareamento dos times ------------------------------------------------------------------------------------------


def source_games(fixtures: Iterable[Fixture]) -> list[SourceGame]:
    return [
        SourceGame(f.kickoff_utc, f.home.id, f.away.id, (f.home_goals, f.away_goals))
        for f in fixtures
        if f.status == "finished" and f.home_goals is not None and f.away_goals is not None
    ]


def resolve_teams(
    db: Session, league: League, season: str, fixtures: list[Fixture]
) -> tuple[dict[Hashable, int], list[str]]:
    """Pareia pelos jogos disputados (mesmo placar, até 36 h de diferença) e, sem jogos, pelo nome."""
    names: dict[Hashable, str] = {team.id: team.name for f in fixtures for team in (f.home, f.away)}
    known = known_matches(db, league, [season], exclude_source=SOURCE)
    return resolve_teams_shared(db, SOURCE, league, names, source_games(fixtures), known, VOTE_WINDOW, use_score=True)


# --- gravação ------------------------------------------------------------------------------------------------------


def store_fixtures(db: Session, league: League, season: str, fixtures: list[Fixture], raw: bytes) -> SyncSummary:
    mapping, unmatched = resolve_teams(db, league, season, fixtures)
    existing = {
        (m.home_team_id, m.away_team_id): m
        for m in db.scalars(select(Match).where(Match.league == league.id, Match.season == season))
    }
    created = updated = 0
    stored = 0
    for fixture in sorted(fixtures, key=lambda f: _STATUS_ORDER[f.status]):
        home, away = mapping.get(fixture.home.id), mapping.get(fixture.away.id)
        if home is None or away is None:
            continue
        stored += 1
        match = existing.get((home, away))
        if match is None:
            match = Match(league=league.id, season=season, home_team_id=home, away_team_id=away, source=SOURCE)
            db.add(match)
            existing[(home, away)] = match
            created += 1
        else:
            updated += 1
        match.football_data_org_id = fixture.id
        match.matchday = fixture.matchday
        if match.source != SOURCE:
            # Jogo já importado do football-data.co.uk: placar, estatísticas e odds de lá continuam valendo.
            continue
        match.kickoff_utc = fixture.kickoff_utc
        match.kickoff_has_time = True
        match.status = fixture.status
        match.home_goals, match.away_goals = fixture.home_goals, fixture.away_goals
        match.home_goals_ht, match.away_goals_ht = fixture.home_goals_ht, fixture.away_goals_ht
    db.add(
        DataImport(
            source=SOURCE,
            league=league.id,
            season=season,
            file_sha256=hashlib.sha256(raw).hexdigest(),
            matches=stored,
            quotes=0,
            skipped_rows=len(fixtures) - stored,
        )
    )
    db.commit()
    return SyncSummary(league.id, season, stored, created, updated, tuple(unmatched))


def fetch_league(league: League, token: str, fetch: Callable[..., HttpResponse] = get_json) -> tuple[object, bytes]:
    """Uma requisição: todos os jogos da temporada atual da liga."""
    try:
        response = fetch(f"{BASE_URL}/competitions/{league.football_data_org}/matches", headers={"X-Auth-Token": token})
    except HttpNetworkError:
        raise FootballDataOrgError("network") from None
    if response.status in (400, 401, 403):
        raise FootballDataOrgError("invalid_key")
    if response.status == 429:
        raise FootballDataOrgError("rate_limited")
    if response.status != 200:
        raise FootballDataOrgError("unknown")
    return response.body, json.dumps(response.body, sort_keys=True).encode()


def sync_league(db: Session, league: League, token: str, fetch: Callable[..., HttpResponse] = get_json) -> SyncSummary:
    body, raw = fetch_league(league, token, fetch)
    season = season_label(league, body)
    return store_fixtures(db, league, season, parse_matches(body), raw)


# 5 ligas = 5 requisições; o limite do plano grátis é 10 por minuto. A pausa deixa folga para outros usos.
SECONDS_BETWEEN_CALLS = 2.0
# Intervalo mínimo entre duas atualizações completas pedidas pela tela.
MIN_INTERVAL_BETWEEN_SYNCS = timedelta(minutes=5)


def last_sync_at(db: Session) -> datetime | None:
    value = db.scalar(
        select(DataImport.imported_at)
        .where(DataImport.source == SOURCE)
        .order_by(DataImport.imported_at.desc())
        .limit(1)
    )
    return as_utc(value) if value is not None else None


def sync_all(
    db: Session,
    leagues: Iterable[League],
    token: str,
    pause: Callable[[float], None],
    fetch: Callable[..., HttpResponse] = get_json,
) -> list[SyncSummary]:
    summaries: list[SyncSummary] = []
    for index, league in enumerate(leagues):
        if index:
            pause(SECONDS_BETWEEN_CALLS)
        summaries.append(sync_league(db, league, token, fetch))
    return summaries
