"""Ao vivo pela Sportmonks, plano grátis: todos os jogos da Premier League e da Bundesliga.

O que o plano grátis entrega (verificado em 24/11/2026): placar, minuto, eventos (gols, cartões, substituições, VAR),
por time só posse, escanteios, gols e cartões amarelos, e **por jogador** dezenas de dados ao vivo (chutes, chutes no
gol, passes-chave, faltas, defesas...). Os chutes do time são a soma dos jogadores. xG, Pressure Index e "trends" são
complementos pagos (a fonte responde 403).

Uma requisição (`/livescores`, com filtro das duas ligas) traz todos os jogos de 15 minutos antes do apito a
15 minutos depois do fim. O coletor só consulta quando o calendário tem jogo dessas ligas nessa janela, uma vez por
minuto (~110 por jogo, do limite de ~180 por hora). O token vai no cabeçalho e nunca é registrado.

A Premier League e a Bundesliga no plano grátis podem ser uma condição temporária da Sportmonks: se sumirem da
resposta, o coletor só não encontra os jogos (nada quebra).
"""

import difflib
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.config import Settings
from intellisports.models import LivePlayer, LiveTrack, Match, SourceQuota, Team, TeamAlias, User, as_utc
from intellisports.services import alerts, api_football, live, notifications
from intellisports.services.connections import SPORTMONKS
from intellisports.services.credentials import MissingCredentialError, load_secret
from intellisports.services.http import HttpNetworkError, HttpResponse, get_json
from intellisports.services.leagues import LEAGUES
from intellisports.services.team_matching import normalize_name

logger = logging.getLogger("intellisports.sportmonks")

SOURCE = live.SPORTMONKS_SOURCE
BASE_URL = "https://api.sportmonks.com/v3/football"
LEAGUE_IDS = {"EPL": 8, "BUNDESLIGA": 82}
INCLUDES = "participants;scores;state;periods;statistics.type;events.type;lineups.details.type"
POLL_EVERY = timedelta(seconds=60)
WINDOW_BEFORE = timedelta(minutes=15)
WINDOW_AFTER = timedelta(hours=2, minutes=45)
LINK_WINDOW = timedelta(hours=3)
RATE_RESERVE = 20  # nunca gastar as últimas 20 requisições da hora

# Estado da Sportmonks -> código curto que o resto do ao vivo já entende (o mesmo da API-Football).
STATUS = {
    "NS": "NS",
    "INPLAY_1ST_HALF": "1H",
    "HT": "HT",
    "INPLAY_2ND_HALF": "2H",
    "BREAK": "BT",
    "INPLAY_ET": "ET",
    "EXTRA_TIME_BREAK": "BT",
    "INPLAY_PENALTIES": "P",
    "PEN_BREAK": "P",
    "FT": "FT",
    "AET": "AET",
    "FT_PEN": "PEN",
    "POSTPONED": "PST",
    "CANCELLED": "CANC",
    "ABANDONED": "ABD",
    "SUSPENDED": "SUSP",
    "INTERRUPTED": "INT",
    "AWARDED": "AWD",
    "WO": "WO",
}
EVENTS = {
    "GOAL": ("Goal", "Normal Goal"),
    "PENALTY": ("Goal", "Penalty"),
    "OWNGOAL": ("Goal", "Own Goal"),
    "MISSED_PENALTY": ("Goal", "Missed Penalty"),
    "YELLOWCARD": ("Card", "Yellow Card"),
    "REDCARD": ("Card", "Red Card"),
    "YELLOWREDCARD": ("Card", "Second Yellow / Red Card"),
    "SUBSTITUTION": ("subst", "Substituição"),
    "VAR": ("Var", "VAR"),
    "VAR_CARD": ("Var", "VAR (cartão)"),
}
# Dados por jogador somados para o time (nomes como na fonte, em minúsculas).
TEAM_FROM_PLAYERS = {
    "shots_total": "shots",
    "shots_on_target": "shots_on",
    "fouls": "fouls",
    "saves": "saves",
    "key_passes": "key_passes",
    "offsides": "offsides",
}
TEAM_STATS = {"corners": "corners", "ball_possession": "possession", "yellowcards": "yellow"}


class SportmonksError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class PlayerLine:
    player_id: int
    side: str
    name: str
    number: int | None
    starter: bool
    formation_field: str | None
    stats: dict[str, float]


@dataclass(frozen=True)
class SmFixture:
    state: api_football.FixtureState
    players: list[PlayerLine] = field(default_factory=list)


def _type(item: dict[str, Any]) -> str:
    t = item.get("type")
    return str(t.get("developer_name") or "").lower() if isinstance(t, dict) else ""


def _value(item: dict[str, Any]) -> float | None:
    data = item.get("data")
    value = data.get("value") if isinstance(data, dict) else None
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def parse_fixture(item: dict[str, Any]) -> SmFixture:
    """Converte um jogo da Sportmonks no mesmo formato da foto da API-Football, mais os jogadores."""
    sides: dict[int, str] = {}
    names = {"home": "", "away": ""}
    for p in item.get("participants") or []:
        location = (p.get("meta") or {}).get("location")
        if location in ("home", "away"):
            sides[int(p["id"])] = location
            names[location] = str(p.get("name") or "")
    goals = {"home": 0, "away": 0}
    for score in item.get("scores") or []:
        if score.get("description") == "CURRENT":
            detail = score.get("score") or {}
            if detail.get("participant") in goals:
                goals[detail["participant"]] = int(detail.get("goals") or 0)
    state_name = str((item.get("state") or {}).get("developer_name") or "NS")
    status = STATUS.get(state_name, state_name[:6])
    periods = item.get("periods") or []
    ticking = [p for p in periods if p.get("ticking")]
    minute = int((ticking or periods or [{}])[-1].get("minutes") or 0) if periods else 0
    if status == "HT":
        minute = max(minute, 45)
    if status in api_football.FINISHED:
        minute = max(minute, 90)

    stats: dict[str, dict[str, float]] = {"home": {}, "away": {}}
    for row in item.get("statistics") or []:
        side = sides.get(int(row.get("participant_id") or 0))
        key = TEAM_STATS.get(_type(row))
        value = _value(row)
        if side and key and value is not None:
            stats[side][key] = value

    players: list[PlayerLine] = []
    for line in item.get("lineups") or []:
        side = sides.get(int(line.get("team_id") or 0))
        if side is None:
            continue
        values = {}
        for d in line.get("details") or []:
            value = _value(d)
            if value is not None and _type(d):
                values[_type(d)] = value
        for source_key, team_key in TEAM_FROM_PLAYERS.items():
            if source_key in values:
                stats[side][team_key] = stats[side].get(team_key, 0.0) + values[source_key]
        players.append(
            PlayerLine(
                player_id=int(line.get("player_id") or 0),
                side=side,
                name=str(line.get("player_name") or ""),
                number=line.get("jersey_number"),
                starter=line.get("type_id") == 11,  # 11 = titular, 12 = banco
                formation_field=line.get("formation_field"),
                stats=values,
            )
        )

    events: list[api_football.FixtureEvent] = []
    for e in item.get("events") or []:
        mapped = EVENTS.get(_type(e).upper())
        side = sides.get(int(e.get("participant_id") or 0))
        if mapped is None or side is None or e.get("minute") is None:
            continue
        stats[side]["red"] = stats[side].get("red", 0.0) + (1.0 if "Red" in mapped[1] else 0.0)
        events.append(
            api_football.FixtureEvent(
                minute=int(e["minute"]),
                extra=int(e.get("extra_minute") or 0),
                side=side,
                type=mapped[0],
                detail=mapped[1],
                player=str(e.get("player_name") or "")[:120],
            )
        )

    kickoff = datetime.fromtimestamp(int(item.get("starting_at_timestamp") or 0), UTC)
    state = api_football.FixtureState(
        fixture_id=int(item["id"]),
        league_id=int(item.get("league_id") or 0),
        kickoff_utc=kickoff,
        status=status,
        minute=minute,
        extra=None,
        home=names["home"],
        away=names["away"],
        home_goals=goals["home"],
        away_goals=goals["away"],
        stats=stats,
        events=events,
    )
    return SmFixture(state, players)


# --- chamadas ------------------------------------------------------------------------------------------------------


def rate_left(db: Session, now: datetime) -> int | None:
    row = db.get(SourceQuota, SOURCE)
    if row is None or row.remaining is None or now - as_utc(row.updated_at) > timedelta(hours=1):
        return None  # a janela de uma hora já virou
    return row.remaining


def fetch_live(
    db: Session, token: str, now: datetime, fetch: Callable[..., HttpResponse] = get_json
) -> list[SmFixture]:
    left = rate_left(db, now)
    if left is not None and left <= RATE_RESERVE:
        raise SportmonksError("rate_reserve")
    leagues = ",".join(str(i) for i in LEAGUE_IDS.values())
    url = f"{BASE_URL}/livescores?include={INCLUDES}&filters=fixtureLeagues:{leagues}"
    try:
        response = fetch(url, headers={"Authorization": token}, timeout=60)
    except HttpNetworkError:
        raise SportmonksError("network") from None
    body = response.body if isinstance(response.body, dict) else {}
    rate = body.get("rate_limit")
    if isinstance(rate, dict) and rate.get("remaining") is not None:
        row = db.get(SourceQuota, SOURCE) or SourceQuota(source=SOURCE)
        row.remaining, row.updated_at = int(rate["remaining"]), now
        db.merge(row)
        db.commit()
    if response.status in (401, 403):
        raise SportmonksError("invalid_key")
    if response.status == 429:
        raise SportmonksError("rate_limited")
    if response.status != 200:
        raise SportmonksError("unknown")
    data = body.get("data")
    return [parse_fixture(i) for i in data if isinstance(i, dict)] if isinstance(data, list) else []


# --- pareamento com o calendário ---------------------------------------------------------------------------------


def _similarity(name: str, candidates: set[str]) -> float:
    target = normalize_name(name)
    return max((difflib.SequenceMatcher(None, target, normalize_name(c)).ratio() for c in candidates), default=0.0)


def link(db: Session, state: api_football.FixtureState) -> Match | None:
    """O jogo do nosso calendário: mesmo id já gravado, ou mesma liga, horário perto e nomes parecidos."""
    known = db.scalar(select(Match).where(Match.sportmonks_id == state.fixture_id))
    if known is not None:
        return known
    league_id = next((k for k, v in LEAGUE_IDS.items() if v == state.league_id), None)
    if league_id is None:
        return None
    candidates = db.scalars(
        select(Match).where(
            Match.league == league_id,
            Match.kickoff_utc >= state.kickoff_utc - LINK_WINDOW,
            Match.kickoff_utc <= state.kickoff_utc + LINK_WINDOW,
            Match.sportmonks_id.is_(None),
        )
    ).all()
    best: tuple[float, Match] | None = None
    for match in candidates:
        scores = []
        for team_id, name in ((match.home_team_id, state.home), (match.away_team_id, state.away)):
            team = db.get(Team, team_id)
            names = {team.name} if team else set()
            names |= set(db.scalars(select(TeamAlias.alias).where(TeamAlias.team_id == team_id)))
            scores.append(_similarity(name, names))
        score = sum(scores) / 2
        if best is None or score > best[0]:
            best = (score, match)
    if best is None or best[0] < 0.6:
        return None
    match = best[1]
    match.sportmonks_id = state.fixture_id
    country = LEAGUES[league_id].country
    for name, team_id in ((state.home, match.home_team_id), (state.away, match.away_team_id)):
        exists = db.scalar(
            select(TeamAlias).where(TeamAlias.source == SOURCE, TeamAlias.country == country, TeamAlias.alias == name)
        )
        if exists is None:
            db.add(TeamAlias(source=SOURCE, country=country, alias=name, team_id=team_id))
    db.flush()
    return match


# --- coleta ----------------------------------------------------------------------------------------------------------


def store_players(db: Session, match: Match, players: list[PlayerLine], now: datetime) -> None:
    for p in players:
        if not p.player_id:
            continue
        row = db.get(LivePlayer, (match.id, p.player_id)) or LivePlayer(match_id=match.id, player_id=p.player_id)
        row.side, row.name, row.number, row.starter = p.side, p.name[:120], p.number, p.starter
        row.formation_field, row.stats, row.updated_at = p.formation_field, p.stats, now
        db.merge(row)


def _track(db: Session, user_id: Any, match: Match, now: datetime) -> LiveTrack:
    track = db.scalar(
        select(LiveTrack).where(
            LiveTrack.user_id == user_id, LiveTrack.match_id == match.id, LiveTrack.source == SOURCE
        )
    )
    if track is None:
        track = LiveTrack(
            user_id=user_id,
            match_id=match.id,
            api_fixture_id=None,
            started_at=now,
            interval_seconds=int(POLL_EVERY.total_seconds()),
            status="active",
            polls=0,
            source=SOURCE,
        )
        db.add(track)
    return track


def relevant_now(db: Session, now: datetime) -> bool:
    """Há jogo da Premier League ou da Bundesliga do apito − 15 min até ~2h45 depois? Sem isso, nenhuma consulta."""
    return (
        db.scalar(
            select(Match.id)
            .where(
                Match.league.in_(list(LEAGUE_IDS)),
                Match.status.in_(("scheduled", "live")),
                Match.kickoff_utc <= now + WINDOW_BEFORE,
                Match.kickoff_utc >= now - WINDOW_AFTER,
            )
            .limit(1)
        )
        is not None
    )


_last_poll: dict[str, datetime] = {}


def poll_due(
    db: Session, settings: Settings, now: datetime, fetch: Callable[..., HttpResponse] = get_json, force: bool = False
) -> int:
    """Uma foto de todos os jogos das duas ligas, se venceu o minuto e há jogo na janela. Devolve quantos jogos."""
    last = _last_poll.get(SOURCE)
    if not force and last is not None and now - last < POLL_EVERY:
        return 0
    if not relevant_now(db, now):
        return 0
    try:
        token = load_secret(db, settings, SPORTMONKS)
    except MissingCredentialError:
        return 0
    _last_poll[SOURCE] = now
    try:
        fixtures = fetch_live(db, token, now, fetch)
    except SportmonksError as error:
        logger.warning("falha na Sportmonks", extra={"code": error.code})
        return 0
    users = list(db.scalars(select(User.id)))
    done = 0
    for fx in fixtures:
        state = fx.state
        if state.status == "NS":
            continue
        match = link(db, state)
        if match is None:
            continue
        finished = state.status in api_football.FINISHED or state.status in api_football.CANCELLED
        tracks = [_track(db, user_id, match, now) for user_id in users]
        if finished and tracks and all(t.status != "active" for t in tracks):
            continue  # o jogo continua na lista por 15 minutos depois do fim: nada novo a gravar
        live.store_state(db, match, state, now, SOURCE)
        store_players(db, match, fx.players, now)
        ended = []
        for track in tracks:
            track.polls += 1
            track.last_polled_at, track.last_error = now, None
            if finished and track.status == "active":
                track.status, track.ended_at = "finished", now
                ended.append(track.user_id)
        db.commit()
        for user_id in users:
            alerts.evaluate_safely(db, user_id, match, now, SOURCE)
        for user_id in ended:
            notifications.notify(
                db,
                user_id,
                "live",
                "Jogo encerrado (Sportmonks)",
                f"{state.home} {state.home_goals} × {state.away_goals} {state.away}.",
                "/ao-vivo",
                now,
            )
        if ended:
            db.commit()
        done += 1
    return done
