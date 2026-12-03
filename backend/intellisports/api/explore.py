"""Menus de navegação: competições, clubes e jogadores (descrição; nada vira sinal)."""

from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Query, status
from pydantic import BaseModel
from sqlalchemy import func, or_, select

from intellisports.api.deps import DbDep, SettingsDep, UserDep, fail
from intellisports.models import Match, Team, as_utc
from intellisports.services import api_football, explore, player_highlights
from intellisports.services.explore import COMPETITIONS, ORDER, ExploreError

router = APIRouter(prefix="/api/explore", tags=["explore"])

_ERRORS = {
    "no_key": "Cadastre a chave da API-Football em Configurações > Conexões para ver estes dados.",
    "quota_reserve": "A cota do dia da API-Football está na reserva: tente amanhã.",
    "quota_exhausted": "A cota do dia da API-Football acabou: tente amanhã.",
    "rate_limited": "A API-Football pediu uma pausa. Tente de novo em alguns minutos.",
    "plan": "O plano atual da API-Football não cobre estes dados.",
    "invalid_key": "A API-Football recusou a chave. Confira em Configurações > Conexões.",
    "network": "Não foi possível falar com a API-Football. Verifique a internet.",
}


def _message(code: str) -> str:
    return _ERRORS.get(code, "A API-Football devolveu um erro inesperado. Tente mais tarde.")


class GameView(BaseModel):
    match_id: int
    league: str
    kickoff_utc: datetime
    status: str
    home: str
    away: str
    home_id: int
    away_id: int
    home_api_id: int | None
    away_api_id: int | None
    home_goals: int | None
    away_goals: int | None


def _games(db: DbDep, matches: list[Match]) -> list[GameView]:
    ids = {m.home_team_id for m in matches} | {m.away_team_id for m in matches}
    teams = {t.id: t for t in db.scalars(select(Team).where(Team.id.in_(ids)))} if ids else {}
    return [
        GameView(
            match_id=m.id,
            league=m.league,
            kickoff_utc=as_utc(m.kickoff_utc),
            status=m.status,
            home=teams[m.home_team_id].name,
            away=teams[m.away_team_id].name,
            home_id=m.home_team_id,
            away_id=m.away_team_id,
            home_api_id=teams[m.home_team_id].api_football_id,
            away_api_id=teams[m.away_team_id].api_football_id,
            home_goals=m.home_goals,
            away_goals=m.away_goals,
        )
        for m in matches
    ]


# --- Competições ------------------------------------------------------------------------------------------------------


class CompetitionSummary(BaseModel):
    code: str
    name: str
    country: str
    api_id: int
    season: str
    games_played: int
    live_now: int
    next_kickoff: datetime | None


@router.get("/competitions")
def competitions(db: DbDep, _: UserDep) -> list[CompetitionSummary]:
    now = explore.now_utc()
    out = []
    for code in ORDER:
        league = COMPETITIONS[code]
        season = explore.db_season(league)
        played = db.scalar(
            select(func.count())
            .select_from(Match)
            .where(Match.league == code, Match.season == season, Match.status == "finished")
        )
        live_now = db.scalar(
            select(func.count()).select_from(Match).where(Match.league == code, Match.status == "live")
        )
        upcoming = db.scalar(
            select(func.min(Match.kickoff_utc)).where(
                Match.league == code, Match.kickoff_utc > now, Match.status == "scheduled"
            )
        )
        out.append(
            CompetitionSummary(
                code=code,
                name=league.name,
                country=league.country,
                api_id=api_football.FEED_LEAGUE_IDS[code],
                season=season,
                games_played=int(played or 0),
                live_now=int(live_now or 0),
                next_kickoff=as_utc(upcoming) if upcoming else None,
            )
        )
    return out


class StandingView(BaseModel):
    group: str
    rank: int
    team: str
    team_id: int | None
    api_team_id: int
    played: int
    win: int
    draw: int
    lose: int
    goals_for: int
    goals_against: int
    points: int
    form: str
    description: str
    home: dict[str, int] = {}
    away: dict[str, int] = {}
    stakes: dict[str, Any] | None = None  # o que ainda disputa (melhor e pior colocação possíveis)


class CompetitionDetail(BaseModel):
    summary: CompetitionSummary
    numbers: dict[str, float | int | None]
    standings: list[StandingView]
    standings_error: str | None
    upcoming: list[GameView]
    results: list[GameView]


@router.get("/competitions/{code}")
def competition(code: str, db: DbDep, settings: SettingsDep, user: UserDep) -> CompetitionDetail:
    if code not in COMPETITIONS:
        fail(status.HTTP_404_NOT_FOUND, "competition_not_found", "Competição não encontrada.")
    league = COMPETITIONS[code]
    now = explore.now_utc()
    summary = next(c for c in competitions(db, user) if c.code == code)
    standings: list[StandingView] = []
    error = None
    try:
        path = f"/standings?league={api_football.FEED_LEAGUE_IDS[code]}&season={explore.api_season(league)}"
        rows = explore.parse_standings(explore.cached(db, settings, "standings", path, now))
        for r in rows:
            team = explore.team_by_api(db, r.api_team_id, r.team, code)
            standings.append(StandingView(team_id=team.id if team else None, **r.__dict__))
        db.commit()
        if len({s.group for s in standings}) == 1:
            from intellisports.services import league_board

            table = {s.api_team_id: (s.points, s.played) for s in standings}
            found = league_board.stakes(code, table)
            standings = [s.model_copy(update={"stakes": found.get(s.api_team_id)}) for s in standings]
    except ExploreError as e:
        error = _message(e.code)
    upcoming = db.scalars(
        select(Match)
        .where(Match.league == code, Match.kickoff_utc > now - timedelta(hours=3), Match.status != "finished")
        .order_by(Match.kickoff_utc)
        .limit(20)
    ).all()
    results = db.scalars(
        select(Match)
        .where(Match.league == code, Match.status == "finished", Match.home_goals.is_not(None))
        .order_by(Match.kickoff_utc.desc())
        .limit(20)
    ).all()
    return CompetitionDetail(
        summary=summary,
        numbers=explore.season_numbers(explore._finished(db, code, explore.db_season(league))),
        standings=standings,
        standings_error=error if not standings else None,
        upcoming=_games(db, list(upcoming)),
        results=_games(db, list(results)),
    )


# --- Clubes -----------------------------------------------------------------------------------------------------------


class ClubItem(BaseModel):
    id: int
    name: str
    api_id: int | None


class ClubGroup(BaseModel):
    code: str
    name: str
    clubs: list[ClubItem]


@router.get("/clubs")
def clubs(db: DbDep, _: UserDep) -> list[ClubGroup]:
    groups = []
    for code in ORDER:
        league = COMPETITIONS[code]
        season = explore.db_season(league)
        ids = (
            select(Match.home_team_id)
            .where(Match.league == code, Match.season == season)
            .union(select(Match.away_team_id).where(Match.league == code, Match.season == season))
        )
        teams = db.scalars(select(Team).where(Team.id.in_(ids)).order_by(Team.name)).all()
        groups.append(
            ClubGroup(
                code=code,
                name=league.name,
                clubs=[ClubItem(id=t.id, name=t.name, api_id=t.api_football_id) for t in teams],
            )
        )
    return groups


class FormGameView(BaseModel):
    kickoff_utc: datetime
    competition: str
    home: bool
    opponent: str
    goals_for: int
    goals_against: int
    result: str
    match_id: int | None


class SquadPlayerView(BaseModel):
    id: int
    name: str
    age: int | None
    number: int | None
    position: str


class ClubDetail(BaseModel):
    id: int
    name: str
    country: str
    api_id: int | None
    competitions: list[str]
    recent: list[FormGameView]
    home: dict[str, Any]
    away: dict[str, Any]
    upcoming: list[GameView]
    squad: list[SquadPlayerView]
    squad_error: str | None


@router.get("/clubs/{team_id}")
def club(team_id: int, db: DbDep, settings: SettingsDep, _: UserDep) -> ClubDetail:
    team = db.get(Team, team_id)
    if team is None:
        fail(status.HTTP_404_NOT_FOUND, "club_not_found", "Clube não encontrado.")
    now = explore.now_utc()
    played = db.scalars(
        select(Match.league)
        .where(or_(Match.home_team_id == team_id, Match.away_team_id == team_id), Match.league.in_(list(COMPETITIONS)))
        .distinct()
    ).all()
    upcoming = db.scalars(
        select(Match)
        .where(
            or_(Match.home_team_id == team_id, Match.away_team_id == team_id),
            Match.kickoff_utc > now - timedelta(hours=3),
            Match.status != "finished",
        )
        .order_by(Match.kickoff_utc)
        .limit(6)
    ).all()
    squad: list[SquadPlayerView] = []
    squad_error = None
    if team.api_football_id is None:
        squad_error = (
            "Elenco disponível quando o clube aparecer na agenda do ao vivo (o código dele ainda não é conhecido)."
        )
    else:
        try:
            items = explore.cached(db, settings, "squad", f"/players/squads?team={team.api_football_id}", now)
            squad = [SquadPlayerView(**p.__dict__) for p in explore.parse_squad(items)]
        except ExploreError as e:
            squad_error = _message(e.code)
    return ClubDetail(
        id=team.id,
        name=team.name,
        country=team.country,
        api_id=team.api_football_id,
        competitions=[c for c in ORDER if c in played],
        recent=[FormGameView(result=g.result, **g.__dict__) for g in explore.recent_games(db, team_id, now)],
        home=explore.side_frequencies(db, team_id, True, now),
        away=explore.side_frequencies(db, team_id, False, now),
        upcoming=_games(db, list(upcoming)),
        squad=squad,
        squad_error=squad_error,
    )


# --- Jogadores e busca ------------------------------------------------------------------------------------------------


@router.get("/players/highlights")
def players_highlights(db: DbDep, _: UserDep) -> dict[str, Any]:
    """Tela inicial de Jogadores, só com o banco (sem requisição): em campo agora, destaques de hoje e líderes."""
    from datetime import UTC

    return player_highlights.highlights(db, datetime.now(UTC))


@router.get("/players/search")
def player_search(
    db: DbDep, settings: SettingsDep, _: UserDep, q: str = Query(min_length=3, max_length=40)
) -> list[dict[str, Any]]:
    try:
        items = explore.cached(
            db, settings, "search", f"/players/profiles?search={quote(q.strip().lower())}", explore.now_utc()
        )
    except ExploreError as e:
        fail(status.HTTP_502_BAD_GATEWAY, f"api_football_{e.code}", _message(e.code))
    return explore.parse_search(items)[:30]


@router.get("/players/{player_id}")
def player(player_id: int, db: DbDep, settings: SettingsDep, _: UserDep) -> dict[str, Any]:
    now = explore.now_utc()
    try:
        path = f"/players?id={player_id}&season={explore.PLAYER_SEASON}"
        data = explore.parse_player(explore.cached(db, settings, "player", path, now))
    except ExploreError as e:
        fail(status.HTTP_502_BAD_GATEWAY, f"api_football_{e.code}", _message(e.code))
    if data is None:
        fail(status.HTTP_404_NOT_FOUND, "player_not_found", "Jogador sem números nesta temporada.")
    for row in data["competitions"]:
        team = db.scalar(select(Team).where(Team.api_football_id == row["api_team_id"]).limit(1))
        row["team_id"] = team.id if team else None
    return data


@router.get("/search")
def search(db: DbDep, _: UserDep, q: str = Query(min_length=2, max_length=40)) -> list[ClubItem]:
    """Clubes do banco pelo nome (para a busca Ctrl+K). Não gasta cota."""
    teams = db.scalars(select(Team).where(Team.name.ilike(f"%{q.strip()}%")).order_by(Team.name).limit(12)).all()
    return [ClubItem(id=t.id, name=t.name, api_id=t.api_football_id) for t in teams]


# --- Mercado de jogadores (props), 30/11/2026 -------------------------------------------------------------------------


@router.get("/props/players/{player_id}")
def props_profile(player_id: int, db: DbDep, _: UserDep) -> dict[str, Any]:
    """Perfil do jogador pelos nossos dados jogo a jogo: médias, últimos jogos, casa × fora e o próximo jogo."""
    from intellisports.services import player_props

    view = player_props.profile(db, player_id, datetime.now(UTC))
    if view is None:
        fail(status.HTTP_404_NOT_FOUND, "not_found", "Sem jogos deste jogador no nosso histórico.")
    return view


@router.get("/props/matches/{match_id}")
def props_match(match_id: int, db: DbDep, _: UserDep) -> dict[str, Any]:
    """Projeção de cada estatística para os jogadores que os dois times vinham usando, antes do apito."""
    from intellisports.models import PlayerProjection
    from intellisports.services import player_props

    match = db.get(Match, match_id)
    cached = db.get(PlayerProjection, match_id)
    now = datetime.now(UTC)
    # Projeção guardada pela tarefa (calcular leva ~3 s): vale se tem até 6 h ou se o jogo já começou (ela é de antes).
    fresh = cached is not None and as_utc(cached.computed_at) > now - timedelta(hours=6)
    started = match is not None and as_utc(match.kickoff_utc) <= now
    view: dict[str, Any] | None
    if cached is not None and match is not None and (fresh or started):
        view = dict(cached.payload)
    else:
        view = player_props.match_players(db, match_id)
    if view is None or match is None:
        fail(status.HTTP_404_NOT_FOUND, "not_found", "Jogo não encontrado.")
    view["house"] = player_props.house_view(db, match, view["players"], now)
    from intellisports.services import injuries

    injured = injuries.notes_by_player(db, match_id)
    view["players"] = [{**p, "injury": injured.get(p["player_id"])} for p in view["players"]]
    return view


@router.get("/props/compare")
def props_compare(db: DbDep, _: UserDep, league: str, stat: str = "shots", min_minutes: int = 450) -> dict[str, Any]:
    """Jogadores de uma liga ordenados por uma estatística por 90 minutos (só organiza: não indica onde apostar)."""
    from intellisports.forecasting.player_props import STATS
    from intellisports.services import player_props

    if stat not in STATS:
        fail(status.HTTP_400_BAD_REQUEST, "bad_stat", "Estatística desconhecida.")
    return player_props.compare(db, league, stat, datetime.now(UTC), max(90, min(min_minutes, 3000)))


# --- Tela Jogadores: abas Jogos, Explorar e Buscar (01/12/2026) -------------------------------------------------------


def _check_stat(stat: str) -> None:
    from intellisports.forecasting.player_props import STATS

    if stat not in STATS:
        fail(status.HTTP_400_BAD_REQUEST, "bad_stat", "Estatística desconhecida.")


@router.get("/props/board")
def props_board(db: DbDep, _: UserDep, stat: str = "shots", day: int | None = None) -> dict[str, Any]:
    """Jogadores dos jogos de hoje e dos próximos 3 dias, por jogo e por time (projeções pré-calculadas)."""
    from intellisports.services import player_board

    _check_stat(stat)
    return player_board.games_view(db, datetime.now(UTC), stat, day)


@router.get("/props/leagues")
def props_leagues(db: DbDep, _: UserDep) -> list[dict[str, Any]]:
    """Competições com números por jogador na última temporada."""
    from intellisports.services import player_board

    return player_board.leagues(db, datetime.now(UTC))


@router.get("/props/explore")
def props_explore(
    db: DbDep, _: UserDep, league: str, stat: str = "shots", period: str = "season", line: float = 0.5,
    min_minutes: int = 450,
) -> dict[str, Any]:  # fmt: skip
    """Jogadores de uma competição numa estatística, com a taxa de acerto da linha (só organiza: não é dica)."""
    from intellisports.services import player_board

    _check_stat(stat)
    if period not in player_board.PERIODS:
        fail(status.HTTP_400_BAD_REQUEST, "bad_period", "Período desconhecido.")
    return player_board.explore(
        db, league, stat, datetime.now(UTC), period, max(0.5, min(line, 9.5)), max(0, min(min_minutes, 3000))
    )


@router.get("/props/search")
def props_search(db: DbDep, _: UserDep, q: str = Query(min_length=2, max_length=40)) -> list[dict[str, Any]]:
    """Jogadores do nosso banco pelo nome. Não gasta cota."""
    from intellisports.services import player_board

    return player_board.local_search(db, q)


# --- Competições: a liga inteira lado a lado (02/12/2026) -------------------------------------------------------------


def _check_code(code: str) -> None:
    if code not in COMPETITIONS:
        fail(status.HTTP_404_NOT_FOUND, "competition_not_found", "Competição não encontrada.")


@router.get("/leagues")
def leagues_overview(db: DbDep, _: UserDep) -> list[dict[str, Any]]:
    """As 11 competições, com jogos no banco, ao vivo, próximo jogo e se estão ativas (ou o motivo de não estarem)."""
    from intellisports.services import league_board

    return league_board.overview(db, explore.now_utc())


@router.get("/leagues/compare")
def leagues_compare(db: DbDep, _: UserDep) -> dict[str, Any]:
    """Comparador de ligas: a temporada atual contra as 3 anteriores e contra a média das ligas."""
    from intellisports.services import league_board

    return league_board.compare(db, explore.now_utc())


@router.get("/leagues/{code}/rounds")
def league_rounds(code: str, db: DbDep, _: UserDep, key: str | None = None) -> dict[str, Any]:
    from intellisports.services import league_board

    _check_code(code)
    return league_board.rounds(db, code, explore.now_utc(), key)


@router.get("/leagues/{code}/teams")
def league_teams(
    code: str, db: DbDep, _: UserDep, stat: str = "goals", period: str = "season", venue: str = "all"
) -> dict[str, Any]:
    from intellisports.services import league_board

    _check_code(code)
    if stat not in league_board.STATS or period not in league_board.PERIODS or venue not in ("all", "home", "away"):
        fail(status.HTTP_400_BAD_REQUEST, "bad_filter", "Filtro desconhecido.")
    return league_board.team_numbers(db, code, stat, period, venue)


@router.get("/leagues/{code}/referees")
def league_referees(code: str, db: DbDep, _: UserDep) -> dict[str, Any]:
    from intellisports.services import league_board

    _check_code(code)
    return league_board.referees(db, code, explore.now_utc())


@router.get("/leagues/match/{match_id}/stakes")
def match_stakes(match_id: int, db: DbDep, _: UserDep) -> dict[str, Any] | None:
    """O que cada time do jogo ainda disputa (None em copas ou sem tabela)."""
    from intellisports.services import league_board

    match = db.get(Match, match_id)
    if match is None:
        fail(status.HTTP_404_NOT_FOUND, "not_found", "Jogo não encontrado.")
    return league_board.match_stakes(db, match)


# --- Clubes: um time de cada vez (02/12/2026) -------------------------------------------------------------------------


def _club(db: DbDep, team_id: int) -> Team:
    team = db.get(Team, team_id)
    if team is None:
        fail(status.HTTP_404_NOT_FOUND, "club_not_found", "Clube não encontrado.")
    return team


@router.get("/club-board/index")
def club_index(db: DbDep, _: UserDep, code: str = "EPL") -> dict[str, Any]:
    """Clubes de uma competição, um por linha (numa copa, só os sem liga acompanhada)."""
    from intellisports.services import club_board

    _check_code(code)
    return club_board.index(db, code, explore.now_utc())


@router.get("/club-board/{team_id}")
def club_header(team_id: int, db: DbDep, _: UserDep) -> dict[str, Any]:
    from intellisports.services import club_board

    return club_board.header(db, _club(db, team_id), explore.now_utc())


@router.get("/club-board/{team_id}/overview")
def club_overview(team_id: int, db: DbDep, _: UserDep) -> dict[str, Any]:
    from intellisports.services import club_board

    return club_board.overview(db, _club(db, team_id), explore.now_utc())


@router.get("/club-board/{team_id}/numbers")
def club_numbers(
    team_id: int, db: DbDep, _: UserDep, comp: str = "league", venue: str = "all", period: str = "season"
) -> dict[str, Any]:
    from intellisports.services import club_board, league_board

    if comp not in ("league", "all") or venue not in ("all", "home", "away") or period not in league_board.PERIODS:
        fail(status.HTTP_400_BAD_REQUEST, "bad_filter", "Filtro desconhecido.")
    return club_board.numbers(db, _club(db, team_id), comp, venue, period)


@router.get("/club-board/{team_id}/games")
def club_games(team_id: int, db: DbDep, _: UserDep, comp: str = "all", venue: str = "all") -> dict[str, Any]:
    from intellisports.services import club_board

    return club_board.games(db, _club(db, team_id), explore.now_utc(), comp, venue)


@router.get("/club-board/{team_id}/squad")
def club_squad(team_id: int, db: DbDep, settings: SettingsDep, _: UserDep) -> dict[str, Any]:
    """Elenco com os números da temporada do nosso banco; a lista da API-Football (cache de 7 dias) completa."""
    from intellisports.services import club_board

    team = _club(db, team_id)
    api_squad = None
    error = None
    if team.api_football_id is not None:
        try:
            items = explore.cached(db, settings, "squad", f"/players/squads?team={team.api_football_id}",
                                   explore.now_utc())  # fmt: skip
            api_squad = explore.parse_squad(items)
        except ExploreError as e:
            error = _message(e.code)
    return {**club_board.squad(db, team, explore.now_utc(), api_squad), "squad_error": error}


@router.get("/club-board/{team_id}/patterns")
def club_patterns(team_id: int, db: DbDep, _: UserDep, comp: str = "league") -> dict[str, Any]:
    from intellisports.services import club_board

    if comp not in ("league", "all"):
        fail(status.HTTP_400_BAD_REQUEST, "bad_filter", "Filtro desconhecido.")
    return club_board.patterns(db, _club(db, team_id), explore.now_utc(), comp)


# --- Jogos da semana (02/12/2026) ------------------------------------------------------------------------------------


@router.get("/week")
def week_board(db: DbDep, _: UserDep) -> dict[str, Any]:
    """Jogos dos próximos 7 dias com o que se espera de cada um e o contexto. Sem odds."""
    from intellisports.services import week_board as wb

    return wb.week(db, explore.now_utc())


@router.get("/week/{match_id}/frequencies")
def week_frequencies(match_id: int, db: DbDep, _: UserDep) -> dict[str, Any]:
    from intellisports.services import week_board as wb

    match = db.get(Match, match_id)
    if match is None:
        fail(status.HTTP_404_NOT_FOUND, "not_found", "Jogo não encontrado.")
    return wb.frequencies(db, match)
