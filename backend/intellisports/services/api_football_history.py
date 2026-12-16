"""Histórico da API-Football gravado no banco de uma só vez: árbitro de cada jogo e, onde o football-data.co.uk não
tem, cartões, escanteios, faltas e chutes (Brasileirão).

Por que: as regras de cartões precisam do árbitro, dos times e do confronto; o football-data.co.uk só traz o árbitro
das ligas inglesas e nenhuma estatística do Brasileirão.

Economia de requisições (a cota é do ao vivo):
- a lista de uma liga numa temporada vem numa requisição só (`/fixtures?league=&season=`), com o árbitro;
- as estatísticas e os eventos vêm em lotes de 20 jogos (`/fixtures?ids=`);
- toda resposta fica guardada em `data/raw/api_football/`: rodar de novo não gasta nada;
- para antes de deixar a cota do dia abaixo de `QUOTA_FLOOR`, que fica para o ao vivo.

Só preenche campos vazios: o que veio do football-data.co.uk nunca é sobrescrito.
"""

import gzip
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from intellisports.models import Match, MatchEventHistory, Team, as_utc
from intellisports.services import api_football, team_matching
from intellisports.services.leagues import ALL_LEAGUES, League

# Códigos das ligas na API-Football (conferidos em 27/11/2026 pela lista de ligas; as do ao vivo em api_football).
HISTORY_LEAGUE_IDS = {
    "SERIE_A": 135,
    "LA_LIGA": 140,
    "BUNDESLIGA": 78,
    "BRASILEIRAO": 71,
    "LIGUE_1": 61,
    "LIGUE_2": 62,
    "EREDIVISIE": 88,
    "PRIMEIRA_LIGA": 94,
    "SUPER_LIG": 203,
    "SERIE_B": 136,
    "SEGUNDA": 141,
    "BUNDESLIGA_2": 79,
    "CHAMPIONSHIP": 40,
    "EPL": 39,  # árbitro e estatísticas já vêm dos CSVs; entra pelo código dos jogos (eventos históricos)
    "LEAGUE_ONE": 41,
    "LEAGUE_TWO": 42,  # já tem árbitro nos CSVs; entra para os times ganharem o código (o ao vivo cria jogos)
}
STATS_LEAGUES = {"BRASILEIRAO"}  # as outras já têm estatísticas do football-data.co.uk
IDS_PER_CALL = 20
SPACING_SECONDS = 1.5
QUOTA_FLOOR = 2500  # o ao vivo gastou ~650 num dia de Champions; um sábado cheio deve chegar a ~1.500
LINK_WINDOW = timedelta(hours=30)  # temporadas antigas do football-data.co.uk só têm a data (meia-noite de Londres)
SOURCE = "api_football"
PLAYED = {"FT", "AET", "PEN"}
STAT_COLUMNS = {
    "corners": ("home_corners", "away_corners"),
    "fouls": ("home_fouls", "away_fouls"),
    "yellow": ("home_yellow", "away_yellow"),
    "red": ("home_red", "away_red"),
    "shots": ("home_shots", "away_shots"),
    "shots_on": ("home_shots_on_target", "away_shots_on_target"),
    "xg": ("home_xg", "away_xg"),
}


class QuotaFloorReachedError(Exception):
    """A cota do dia chegou ao piso reservado para o ao vivo."""


@dataclass(frozen=True)
class ListedGame:
    fixture_id: int
    kickoff_utc: datetime
    home_id: int
    home: str
    away_id: int
    away: str
    score: tuple[int, int] | None
    referee: str | None


def season_param(league: League, season: str) -> int:
    """'2016/17' → 2016; '2012' → 2012 (a API usa o ano de início)."""
    return int(season.split("/")[0])


def parse_list(items: list[dict[str, Any]]) -> list[ListedGame]:
    """Jogos encerrados da lista de uma liga numa temporada."""
    out = []
    for item in items:
        fixture, teams, goals = item.get("fixture") or {}, item.get("teams") or {}, item.get("goals") or {}
        if (fixture.get("status") or {}).get("short") not in api_football.FINISHED:
            continue
        home, away = teams.get("home") or {}, teams.get("away") or {}
        if not fixture.get("id") or not fixture.get("date") or not home.get("id") or not away.get("id"):
            continue
        score = (
            (int(goals["home"]), int(goals["away"]))
            if goals.get("home") is not None and goals.get("away") is not None
            else None
        )
        out.append(
            ListedGame(
                fixture_id=int(fixture["id"]),
                kickoff_utc=datetime.fromisoformat(str(fixture["date"])).astimezone(UTC),
                home_id=int(home["id"]),
                home=str(home.get("name") or ""),
                away_id=int(away["id"]),
                away=str(away.get("name") or ""),
                score=score,
                referee=api_football.clean_referee(fixture.get("referee")),
            )
        )
    return out


def stats_from_item(item: dict[str, Any]) -> dict[str, float | int]:
    """Colunas do jogo a partir de um item de `/fixtures?ids=` (estatísticas; sem elas, só cartões pelos eventos).

    A fonte omite a estatística quando vale zero: com o bloco de estatísticas presente, campo ausente = 0.
    """
    state = api_football.parse_fixture(item)
    values: dict[str, float | int] = {}
    cards = [e for e in state.events if e.type == "Card"]

    def from_events(side: str, kind: str) -> int:
        return sum(1 for e in cards if e.side == side and kind in e.detail.lower())

    if state.stats.get("home") or state.stats.get("away"):
        home, away = state.stats.get("home", {}), state.stats.get("away", {})
        for key, (home_col, away_col) in STAT_COLUMNS.items():
            if key not in home and key not in away:
                # Ausente nos dois times: a fonte não mediu (ex.: faltas em parte de 2015), não é zero. Cartões
                # ausentes nos dois saem dos eventos (jogo sem cartão tem eventos e nenhum cartão).
                if key in ("yellow", "red") and state.events:
                    values[home_col], values[away_col] = from_events("home", key), from_events("away", key)
                continue
            for side, col in (("home", home_col), ("away", away_col)):
                raw = state.stats.get(side, {}).get(key)
                values[col] = float(raw) if key == "xg" and raw is not None else int(raw or 0)
        return values
    # Sem estatísticas (2012–2014): cartões só se os eventos trazem algum cartão. Nesses anos a fonte lista gols e
    # substituições sem cartões; gravar zero aí seria inventar jogos limpos.
    if not cards:
        return values
    for side in ("home", "away"):
        values[f"{side}_yellow"], values[f"{side}_red"] = from_events(side, "yellow"), from_events(side, "red")
    return values


def fill_empty(match: Match, values: dict[str, float | int]) -> int:
    """Preenche só as colunas vazias; devolve quantas foram preenchidas."""
    filled = 0
    for col, value in values.items():
        if getattr(match, col) is None:
            setattr(match, col, value)
            filled += 1
    return filled


def link_games(db: Session, league: League, season: str, games: list[ListedGame]) -> tuple[dict[int, Match], list[str]]:
    """Pareia os jogos da API com os do banco: times por jogos e placar (com apelidos), depois jogo pelo horário."""
    matches = list(db.scalars(select(Match).where(Match.league == league.id, Match.season == season)))
    known = [
        team_matching.KnownMatch(
            as_utc(m.kickoff_utc),
            m.home_team_id,
            m.away_team_id,
            (m.home_goals, m.away_goals) if m.home_goals is not None and m.away_goals is not None else None,
        )
        for m in matches
    ]
    names: dict[Any, str] = {}
    for g in games:
        names[g.home_id], names[g.away_id] = g.home, g.away
    source_games = [team_matching.SourceGame(g.kickoff_utc, g.home_id, g.away_id, g.score) for g in games]
    mapping, unmatched = team_matching.resolve_teams(
        db, SOURCE, league, names, source_games, known, LINK_WINDOW, use_score=True
    )
    by_teams: dict[tuple[int, int], list[Match]] = {}
    for m in matches:
        by_teams.setdefault((m.home_team_id, m.away_team_id), []).append(m)
    linked: dict[int, Match] = {}
    for g in games:
        home, away = mapping.get(g.home_id), mapping.get(g.away_id)
        if home is None or away is None:
            continue
        near = [m for m in by_teams.get((home, away), []) if abs(as_utc(m.kickoff_utc) - g.kickoff_utc) <= LINK_WINDOW]
        if len(near) == 1:
            linked[g.fixture_id] = near[0]
    for key, team_id in mapping.items():
        api_id = int(str(key))
        team = db.get(Team, team_id)
        taken = db.scalars(select(Team.id).where(Team.api_football_id == api_id)).first()
        if team is not None and team.api_football_id is None and taken is None:
            team.api_football_id = api_id
    return linked, unmatched


class CachedApi:
    """Chamadas à API-Football com cache em disco e piso de cota para o ao vivo."""

    def __init__(
        self,
        db: Session,
        api_key: str,
        raw_dir: Path,
        floor: int = QUOTA_FLOOR,
        pause: Callable[[float], None] | None = None,
        fetch: Callable[..., Any] | None = None,
    ) -> None:
        self.db, self.api_key, self.raw_dir, self.floor = db, api_key, raw_dir, floor
        self.pause, self.fetch = pause, fetch
        self.requests = 0
        raw_dir.mkdir(parents=True, exist_ok=True)

    def get(self, path: str, fresh: bool = False) -> list[dict[str, Any]]:
        """`fresh`: ignora a cópia em disco (lista de uma temporada em andamento)."""
        file = self.raw_dir / (re.sub(r"[^A-Za-z0-9]+", "_", path).strip("_") + ".json.gz")
        if file.exists() and not fresh:
            data: list[dict[str, Any]] = json.loads(gzip.decompress(file.read_bytes()).decode("utf-8"))
            return data
        now = datetime.now(UTC)
        left = api_football.quota_left(self.db, now)
        if left is not None and left <= self.floor:
            raise QuotaFloorReachedError(str(left))
        if self.requests and self.pause is not None:
            self.pause(SPACING_SECONDS)
        kwargs = {"fetch": self.fetch} if self.fetch is not None else {}
        items = api_football.call(self.db, self.api_key, path, now, **kwargs)
        self.requests += 1
        file.write_bytes(gzip.compress(json.dumps(items).encode("utf-8")))  # ~10× menor no disco
        return items


@dataclass
class LeagueReport:
    league: str
    season: str
    listed: int = 0
    linked: int = 0
    referees: int = 0
    stats_games: int = 0
    unmatched: list[str] | None = None


def import_season(db: Session, api: CachedApi, league_id: str, season: str) -> LeagueReport:
    league = ALL_LEAGUES[league_id]
    report = LeagueReport(league_id, season)
    items = api.get(f"/fixtures?league={HISTORY_LEAGUE_IDS[league_id]}&season={season_param(league, season)}")
    games = parse_list(items)
    report.listed = len(games)
    linked, report.unmatched = link_games(db, league, season, games)
    report.linked = len(linked)
    referees = {g.fixture_id: g.referee for g in games}
    for fixture_id, match in linked.items():
        if referees.get(fixture_id) and match.referee is None:
            match.referee = referees[fixture_id]
            report.referees += 1
        if match.api_football_id is None and not db.scalar(select(Match.id).where(Match.api_football_id == fixture_id)):
            match.api_football_id = fixture_id
    db.commit()
    if league_id in STATS_LEAGUES:
        pending = sorted(fid for fid, m in linked.items() if m.home_corners is None or m.home_yellow is None)
        for start in range(0, len(pending), IDS_PER_CALL):
            chunk = pending[start : start + IDS_PER_CALL]
            for item in api.get(f"/fixtures?ids={'-'.join(str(i) for i in chunk)}"):
                fid = int((item.get("fixture") or {}).get("id") or 0)
                if fid in linked and fill_empty(linked[fid], stats_from_item(item)):
                    report.stats_games += 1
            db.commit()
    return report


# --- ligas criadas pela API-Football (15/12/2026) --------------------------------------------------------------------


def fill_result(match: Match, item: dict[str, Any]) -> int:
    """Estatísticas, placar do intervalo e árbitro nas colunas vazias."""
    values = stats_from_item(item)
    half = (item.get("score") or {}).get("halftime") or {}
    if half.get("home") is not None and half.get("away") is not None:
        values["home_goals_ht"], values["away_goals_ht"] = int(half["home"]), int(half["away"])
    if match.referee is None:
        match.referee = api_football.clean_referee((item.get("fixture") or {}).get("referee"))
    return fill_empty(match, values)


def create_season(db: Session, api: CachedApi, code: str, year: int, fresh: bool) -> tuple[int, int, int]:
    """Cria os jogos encerrados que faltam de uma temporada (`year` = temporada na API) e preenche as estatísticas.

    Devolve (jogos criados ou ligados, jogos com estatísticas, recusados). O placar é o dos 90 minutos.
    """
    from intellisports.services import live_feed, team_history  # tardia: o ao vivo importa muitos serviços

    league_id = api_football.FEED_LEAGUE_IDS[code]
    known = set(db.scalars(select(Match.api_football_id).where(Match.league == code)))
    created = refused = filled = 0
    for item in api.get(f"/fixtures?league={league_id}&season={year}", fresh):
        state = api_football.parse_fixture(item)
        if state.status not in PLAYED or state.fixture_id in known:
            continue
        full = (item.get("score") or {}).get("fulltime") or {}
        if full.get("home") is None or full.get("away") is None:
            continue
        try:
            with db.begin_nested():
                match = live_feed.create_live_only(db, code, state)
                team_history.learn_ids(db, state)
                match.status = "finished"
                match.home_goals, match.away_goals = int(full["home"]), int(full["away"])
                fill_result(match, item)  # intervalo e árbitro já vêm na lista
            created += 1
        except (IntegrityError, ValueError):
            refused += 1
    db.commit()
    pending = {
        m.api_football_id: m
        for m in db.scalars(
            select(Match).where(
                Match.league == code,
                Match.season.like(f"{live_feed.season_name(live_feed.FEED_LEAGUES[code], year)}%"),
                Match.status == "finished",
                Match.home_corners.is_(None),
                Match.api_football_id.is_not(None),
            )
        )
        if m.api_football_id is not None
    }
    ids = sorted(pending)
    for start in range(0, len(ids), IDS_PER_CALL):
        for item in api.get(f"/fixtures?ids={'-'.join(str(i) for i in ids[start : start + IDS_PER_CALL])}"):
            found = pending.get(int((item.get("fixture") or {}).get("id") or 0))
            if found is not None and fill_result(found, item):
                filled += 1
        db.commit()
    return created, filled, refused


# --- eventos históricos ----------------------------------------------------------------------------------------------


def cached_items(raw_dir: Path) -> dict[int, Path]:
    """Jogos que já estão em algum lote `/fixtures?ids=` do cache (ex.: o Brasileirão): não se paga de novo."""
    index: dict[int, Path] = {}
    for file in raw_dir.glob("fixtures_ids_*.json.gz"):
        for part in file.name.removeprefix("fixtures_ids_").removesuffix(".json.gz").split("_"):
            if part.isdigit():
                index[int(part)] = file
    return index


def save_events(db: Session, match: Match, item: dict[str, Any], now: datetime) -> int:
    """Troca os eventos históricos do jogo pelos da fonte; marca o jogo como baixado (mesmo sem eventos)."""
    state = api_football.parse_fixture(item)
    db.query(MatchEventHistory).filter(MatchEventHistory.match_id == match.id).delete()
    for e in state.events:
        db.add(
            MatchEventHistory(
                match_id=match.id, minute=e.minute, extra=e.extra, side=e.side, type=e.type[:12],
                detail=e.detail[:60], player=e.player[:120],
            )
        )  # fmt: skip
    match.history_events_at = now
    fill_empty(match, stats_from_item(item))  # o que faltar (ex.: xG) entra; nada é sobrescrito
    return len(state.events)


def import_events(db: Session, api: CachedApi, league_id: str, season: str, index: dict[int, Path]) -> tuple[int, int]:
    """Eventos dos jogos da temporada que têm código da API e ainda não foram baixados. Devolve (jogos, eventos)."""
    matches = {
        m.api_football_id: m
        for m in db.scalars(
            select(Match).where(
                Match.league == league_id,
                Match.season == season,
                Match.status == "finished",
                Match.api_football_id.is_not(None),
                Match.history_events_at.is_(None),
            )
        )
        if m.api_football_id is not None
    }
    if not matches:
        return 0, 0
    now, games, events = datetime.now(UTC), 0, 0
    items: list[dict[str, Any]] = []
    for file in {index[fid] for fid in matches if fid in index}:
        items += json.loads(gzip.decompress(file.read_bytes()).decode("utf-8"))
    missing = sorted(fid for fid in matches if fid not in index)

    def take(batch: list[dict[str, Any]]) -> None:
        nonlocal games, events
        for item in batch:
            fid = int((item.get("fixture") or {}).get("id") or 0)
            match = matches.get(fid)
            if match is not None and match.history_events_at is None:
                events += save_events(db, match, item, now)
                games += 1
        db.commit()

    take(items)
    for start in range(0, len(missing), IDS_PER_CALL):
        take(api.get(f"/fixtures?ids={'-'.join(str(i) for i in missing[start : start + IDS_PER_CALL])}"))
    return games, events
