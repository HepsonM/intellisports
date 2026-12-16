"""Competições, clubes e jogadores: o que os menus de navegação mostram.

Duas fontes:
- **o próprio banco** (grátis): jogos, resultados, médias da temporada, forma e frequências dos times, próximos jogos;
- **a API-Football Pro** (cota), só quando a tela é aberta e com cache (`api_cache`): classificação (3 h), elenco
  (7 dias), números do jogador na temporada (12 h) e busca de jogadores pelo nome (7 dias). Uma tela aberta de novo
  dentro da validade não gasta nada. Fotos e escudos vêm do servidor de imagens da própria API, que não gasta cota.

Tudo aqui é descrição. Nada entra em modelo, sinal ou Agente de Risco.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from intellisports.config import Settings
from intellisports.models import ApiCache, Match, Team, TeamAlias, TeamGame, as_utc
from intellisports.services import api_football
from intellisports.services import frequencies as freq
from intellisports.services.connections import API_FOOTBALL
from intellisports.services.credentials import MissingCredentialError, load_secret
from intellisports.services.http import HttpResponse, get_json
from intellisports.services.leagues import (
    ALL_LEAGUES,
    API_SEASON_SHIFT,
    CURRENT_BRAZIL_SEASON,
    CURRENT_EUROPE_SEASON,
    LEAGUES,
    LIVE_ONLY_LEAGUES,
    League,
    europe_season_label,
)
from intellisports.services.team_matching import normalize_name

COMPETITIONS: dict[str, League] = {**LEAGUES, **LIVE_ONLY_LEAGUES}
# Ordem do menu: as 5 ligas, as copas europeias, as do Brasil e a Championship.
ORDER = ("EPL", "LA_LIGA", "SERIE_A", "BUNDESLIGA", "BRASILEIRAO", "UCL", "UEL", "LIBERTADORES",
         "COPA_DO_BRASIL", "BRASILEIRAO_B", "CHAMPIONSHIP",
         # Ampliação de 15/12/2026
         "LIGUE_1", "PRIMEIRA_LIGA", "EREDIVISIE", "SUPER_LIG", "BELGIUM_PRO", "SCOTLAND_PREM", "GREECE_SL",
         "AUSTRIA_BL", "SWISS_SL", "DENMARK_SL", "POLAND_EKS", "SAUDI_PL", "JAPAN_J1", "AUSTRALIA_AL", "LIGA_MX", "MLS",
         "ARGENTINA_LP", "COLOMBIA_A", "PERU_L1", "CHILE_PD", "SERIE_B", "SEGUNDA", "BUNDESLIGA_2", "LIGUE_2",
         "LEAGUE_ONE", "LEAGUE_TWO", "UECL", "SUDAMERICANA", "LEAGUE_CUP", "FA_CUP", "COPPA_ITALIA", "COPA_DEL_REY",
         "DFB_POKAL", "TACA_PORTUGAL")  # fmt: skip

TTL = {
    "standings": timedelta(hours=3),
    "squad": timedelta(days=7),
    "player": timedelta(hours=12),
    "search": timedelta(days=7),
}


class ExploreError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def api_season(league: League) -> int:
    year = CURRENT_EUROPE_SEASON if league.calendar == "europe" else CURRENT_BRAZIL_SEASON
    return year + API_SEASON_SHIFT.get(league.id, 0)


def db_season(league: League) -> str:
    return europe_season_label(CURRENT_EUROPE_SEASON) if league.calendar == "europe" else str(CURRENT_BRAZIL_SEASON)


def competition_name(code: str) -> str:
    league = ALL_LEAGUES.get(code) or LIVE_ONLY_LEAGUES.get(code)
    return league.name if league else code


# --- Cache da API-Football ------------------------------------------------------------------------------------------


def cached(
    db: Session,
    settings: Settings,
    kind: str,
    path: str,
    now: datetime,
    fetch: Callable[..., HttpResponse] = get_json,
) -> list[dict[str, Any]]:
    """Resposta da API-Football, do cache quando ainda vale. Sem chave ou sem cota: o último cache, mesmo vencido."""
    key = f"{kind}:{path}"[:200]
    row = db.get(ApiCache, key)
    if row is not None and now - as_utc(row.fetched_at) < TTL[kind]:
        return list(row.payload)
    try:
        api_key = load_secret(db, settings, API_FOOTBALL)
        items = api_football.call(db, api_key, path, now, fetch)
    except MissingCredentialError:
        if row is not None:
            return list(row.payload)
        raise ExploreError("no_key") from None
    except api_football.ApiFootballError as error:
        if row is not None:
            return list(row.payload)
        raise ExploreError(error.code) from None
    row = row or ApiCache(key=key)
    row.fetched_at, row.payload = now, items
    db.merge(row)
    db.commit()
    return items


# --- Times: código da API-Football ↔ time do banco -------------------------------------------------------------------


def team_by_api(db: Session, api_id: int, name: str, league_code: str | None = None) -> Team | None:
    """Time do banco para um time da API-Football: pelo código e, sem ele, pelo nome (ou apelido) entre os times que
    jogaram a competição. Achando pelo nome, grava o código para as próximas vezes (sem commit)."""
    team = db.scalar(select(Team).where(Team.api_football_id == api_id).limit(1))
    if team is not None or not name:
        return team
    target = normalize_name(name)
    query = select(Team)
    if league_code:
        ids = (
            select(Match.home_team_id)
            .where(Match.league == league_code)
            .union(select(Match.away_team_id).where(Match.league == league_code))
        )
        query = query.where(Team.id.in_(ids))
    for candidate in db.scalars(query):
        if normalize_name(candidate.name) == target and candidate.api_football_id is None:
            candidate.api_football_id = api_id
            return candidate
    alias = db.scalar(select(TeamAlias).where(TeamAlias.alias == name).limit(1))
    if alias is not None:
        aliased_team = db.get(Team, alias.team_id)
        if aliased_team is not None and aliased_team.api_football_id is None:
            aliased_team.api_football_id = api_id
            return aliased_team
    return None


# --- Competições -----------------------------------------------------------------------------------------------------


def _finished(db: Session, code: str, season: str) -> list[Match]:
    return list(
        db.scalars(
            select(Match).where(
                Match.league == code,
                Match.season == season,
                Match.status == "finished",
                Match.home_goals.is_not(None),
                Match.away_goals.is_not(None),
            )
        )
    )


def season_numbers(games: list[Match]) -> dict[str, float | int | None]:
    """Médias da temporada a partir dos jogos encerrados do banco."""
    n = len(games)
    if not n:
        return {"games": 0}
    goals = [int(m.home_goals or 0) + int(m.away_goals or 0) for m in games]

    def avg_of(home: str, away: str) -> float | None:
        values = [
            int(getattr(m, home)) + int(getattr(m, away))
            for m in games
            if getattr(m, home) is not None and getattr(m, away) is not None
        ]
        return round(sum(values) / len(values), 2) if len(values) >= max(5, n // 2) else None

    return {
        "games": n,
        "goals_per_game": round(sum(goals) / n, 2),
        "over_2_5": round(sum(g > 2.5 for g in goals) / n, 3),
        "btts": round(sum(1 for m in games if (m.home_goals or 0) > 0 and (m.away_goals or 0) > 0) / n, 3),
        "home_win": round(sum(1 for m in games if (m.home_goals or 0) > (m.away_goals or 0)) / n, 3),
        "draw": round(sum(1 for m in games if m.home_goals == m.away_goals) / n, 3),
        "away_win": round(sum(1 for m in games if (m.home_goals or 0) < (m.away_goals or 0)) / n, 3),
        "corners_per_game": avg_of("home_corners", "away_corners"),
        "yellow_per_game": avg_of("home_yellow", "away_yellow"),
    }


@dataclass(frozen=True)
class StandingRow:
    group: str
    rank: int
    api_team_id: int
    team: str
    played: int
    win: int
    draw: int
    lose: int
    goals_for: int
    goals_against: int
    points: int
    form: str
    description: str
    home: dict[str, int] = field(default_factory=dict)  # jogos, vitórias, empates, derrotas, gols e pontos em casa
    away: dict[str, int] = field(default_factory=dict)


def _split(block: dict[str, Any]) -> dict[str, int]:
    goals = block.get("goals") or {}
    win, draw = int(block.get("win") or 0), int(block.get("draw") or 0)
    return {"played": int(block.get("played") or 0), "win": win, "draw": draw, "lose": int(block.get("lose") or 0),
            "goals_for": int(goals.get("for") or 0), "goals_against": int(goals.get("against") or 0),
            "points": 3 * win + draw}  # fmt: skip


def parse_standings(items: list[dict[str, Any]]) -> list[StandingRow]:
    rows = []
    for item in items:
        for table in (item.get("league") or {}).get("standings") or []:
            for r in table or []:
                team, all_ = r.get("team") or {}, r.get("all") or {}
                goals = all_.get("goals") or {}
                rows.append(
                    StandingRow(
                        group=str(r.get("group") or ""),
                        rank=int(r.get("rank") or 0),
                        api_team_id=int(team.get("id") or 0),
                        team=str(team.get("name") or ""),
                        played=int(all_.get("played") or 0),
                        win=int(all_.get("win") or 0),
                        draw=int(all_.get("draw") or 0),
                        lose=int(all_.get("lose") or 0),
                        goals_for=int(goals.get("for") or 0),
                        goals_against=int(goals.get("against") or 0),
                        points=int(r.get("points") or 0),
                        form=str(r.get("form") or "")[-5:],
                        description=str(r.get("description") or ""),
                        home=_split(r.get("home") or {}),
                        away=_split(r.get("away") or {}),
                    )
                )
    return rows


# --- Clubes ----------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class FormGame:
    kickoff_utc: datetime
    competition: str
    home: bool
    opponent: str
    goals_for: int
    goals_against: int
    match_id: int | None

    @property
    def result(self) -> str:
        return "V" if self.goals_for > self.goals_against else "E" if self.goals_for == self.goals_against else "D"


def recent_games(db: Session, team_id: int, now: datetime, limit: int = 15) -> list[FormGame]:
    """Últimos jogos do time em qualquer competição: os do banco e os trazidos da API-Football, sem repetir."""
    rows = db.scalars(
        select(Match)
        .where(
            or_(Match.home_team_id == team_id, Match.away_team_id == team_id),
            Match.status == "finished",
            Match.home_goals.is_not(None),
            Match.kickoff_utc < now,
        )
        .order_by(Match.kickoff_utc.desc())
        .limit(limit)
    ).all()
    names = {
        t.id: t.name
        for t in db.scalars(
            select(Team).where(Team.id.in_({m.home_team_id for m in rows} | {m.away_team_id for m in rows}))
        )
    }
    games = []
    for m in rows:
        home = m.home_team_id == team_id
        gf, ga = (m.home_goals, m.away_goals) if home else (m.away_goals, m.home_goals)
        games.append(
            FormGame(
                as_utc(m.kickoff_utc),
                competition_name(m.league),
                home,
                names.get(m.away_team_id if home else m.home_team_id, "?"),
                int(gf or 0),
                int(ga or 0),
                m.id,
            )
        )
    known_ids = {m.api_football_id for m in rows if m.api_football_id}
    known_times = [g.kickoff_utc for g in games]
    extra = db.scalars(
        select(TeamGame)
        .where(TeamGame.team_id == team_id, TeamGame.kickoff_utc < now)
        .order_by(TeamGame.kickoff_utc.desc())
        .limit(limit * 2)
    )
    for g in extra:
        kickoff = as_utc(g.kickoff_utc)
        if g.fixture_id in known_ids or any(abs(kickoff - t) < freq.SAME_GAME for t in known_times):
            continue
        games.append(FormGame(kickoff, g.competition, g.is_home, g.opponent, g.goals_for, g.goals_against, None))
        known_times.append(kickoff)
    games.sort(key=lambda g: g.kickoff_utc, reverse=True)
    return games[:limit]


def side_frequencies(db: Session, team_id: int, home: bool, now: datetime) -> dict[str, Any]:
    """Frequência de cada mercado nos últimos 10 jogos do time em casa (ou fora), como na tabela de frequências.

    Aqui é do ponto de vista do time: "venceu" é o time vencer, em casa ou fora.
    """
    games = freq._recent(db, team_id, home, now)
    outcomes = [freq._outcomes(g) for g in games]

    def rate(key: str) -> float | None:
        values = [bool(o[key]) for o in outcomes if o[key] is not None]
        return round(sum(values) / len(values), 3) if values else None

    win, lose = ("home", "away") if home else ("away", "home")
    return {
        "games": len(games),
        "o05ht": rate("o05ht"),
        "o15": rate("o15"),
        "o25": rate("o25"),
        "btts": rate("btts"),
        "win": rate(win),
        "draw": rate("draw"),
        "lose": rate(lose),
    }


@dataclass(frozen=True)
class SquadPlayer:
    id: int
    name: str
    age: int | None
    number: int | None
    position: str


POSITIONS = {
    "Goalkeeper": "Goleiros",
    "Defender": "Defensores",
    "Midfielder": "Meio-campistas",
    "Attacker": "Atacantes",
}


def parse_squad(items: list[dict[str, Any]]) -> list[SquadPlayer]:
    out = []
    for item in items:
        for p in item.get("players") or []:
            out.append(
                SquadPlayer(
                    id=int(p.get("id") or 0),
                    name=str(p.get("name") or ""),
                    age=int(p["age"]) if isinstance(p.get("age"), int) else None,
                    number=int(p["number"]) if isinstance(p.get("number"), int) else None,
                    position=POSITIONS.get(str(p.get("position") or ""), "Outros"),
                )
            )
    return out


# --- Jogadores -------------------------------------------------------------------------------------------------------


def _n(value: Any) -> float | None:
    if isinstance(value, int | float):
        return float(value)
    try:
        return float(str(value)) if value not in (None, "") else None
    except ValueError:
        return None


def parse_player(items: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Perfil e números por competição na temporada."""
    if not items:
        return None
    first = items[0]
    p = first.get("player") or {}
    birth = p.get("birth") or {}
    rows: list[dict[str, Any]] = []
    for s in first.get("statistics") or []:
        games, goals, shots = s.get("games") or {}, s.get("goals") or {}, s.get("shots") or {}
        passes, tackles, duels = s.get("passes") or {}, s.get("tackles") or {}, s.get("duels") or {}
        dribbles, fouls, cards = s.get("dribbles") or {}, s.get("fouls") or {}, s.get("cards") or {}
        apps = _n(games.get("appearences"))
        if not apps:
            continue
        rows.append(
            {
                "competition": str((s.get("league") or {}).get("name") or ""),
                "team": str((s.get("team") or {}).get("name") or ""),
                "api_team_id": int((s.get("team") or {}).get("id") or 0),
                "position": str(games.get("position") or ""),
                "appearances": apps,
                "minutes": _n(games.get("minutes")),
                "rating": round(r, 2) if (r := _n(games.get("rating"))) else None,
                "goals": _n(goals.get("total")) or 0,
                "assists": _n(goals.get("assists")) or 0,
                "shots": _n(shots.get("total")) or 0,
                "shots_on": _n(shots.get("on")) or 0,
                "key_passes": _n(passes.get("key")) or 0,
                "pass_accuracy": _n(passes.get("accuracy")),
                "tackles": _n(tackles.get("total")) or 0,
                "duels_won": _n(duels.get("won")) or 0,
                "dribbles": _n(dribbles.get("success")) or 0,
                "fouls": _n(fouls.get("committed")) or 0,
                "fouls_drawn": _n(fouls.get("drawn")) or 0,
                "yellow": _n(cards.get("yellow")) or 0,
                "red": _n(cards.get("red")) or 0,
                "saves": _n(goals.get("saves")) or 0,
            }
        )
    rows.sort(key=lambda r: -float(r["minutes"] or 0))
    return {
        "id": int(p.get("id") or 0),
        "name": str(p.get("name") or ""),
        "firstname": str(p.get("firstname") or ""),
        "lastname": str(p.get("lastname") or ""),
        "age": p.get("age") if isinstance(p.get("age"), int) else None,
        "birth_date": birth.get("date"),
        "nationality": p.get("nationality"),
        "height": p.get("height"),
        "weight": p.get("weight"),
        "injured": bool(p.get("injured")),
        "competitions": rows,
    }


def parse_search(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for item in items:
        p = item.get("player") or {}
        if not p.get("id"):
            continue
        out.append(
            {
                "id": int(p["id"]),
                "name": str(p.get("name") or ""),
                "age": p.get("age") if isinstance(p.get("age"), int) else None,
                "nationality": p.get("nationality"),
                "position": p.get("position"),
            }
        )
    return out


PLAYER_SEASON = CURRENT_EUROPE_SEASON  # 2026: 2026/27 na Europa e 2026 no Brasil


def now_utc() -> datetime:
    return datetime.now(UTC)
