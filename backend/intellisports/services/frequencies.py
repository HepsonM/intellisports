"""Tabela de frequências por mercado ("Jogos · Gols"): o que aconteceu nos últimos jogos dos dois times.

Para cada jogo dos próximos dias:
- **amostra:** os últimos 10 jogos em casa do mandante e os últimos 10 fora do visitante (20 jogos), todos antes do
  apito (nada do futuro);
- **mercados:** mais de 0,5 gol no 1º tempo, mais de 1,5, mais de 2,5, ambos marcam, vitória do mandante, empate e
  vitória do visitante (no resultado, junta "o mandante venceu em casa" com "o visitante perdeu fora");
- **odd justa por frequência:** 1 ÷ frequência;
- **mercado:** a probabilidade sem margem da foto de odds mais recente (média das casas), quando existe. A diferença
  frequência − mercado é o que interessa: a frequência de 20 jogos tem margem de erro de ~±20 pontos, e o mercado já
  conhece esses números.

É descrição do passado, não sinal. Usar "frequência acima do mercado" para apostar seria uma estratégia nova: precisa
de pré-registro e do Avaliador, como qualquer outra (regras 6 e 7).
"""

import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, aliased

from intellisports.models import Match, Team, TeamGame, as_utc
from intellisports.services.leagues import LEAGUES
from intellisports.services.odds_math import fair_probabilities
from intellisports.services.the_odds_api import latest_book

GAMES_PER_SIDE = 10
MIN_GAMES = 8  # com menos jogos com o dado (ex.: placar do 1º tempo no Brasil), a frequência não é mostrada
MARKETS = ("o05ht", "o15", "o25", "btts", "home", "draw", "away")
MARKET_LABELS = {
    "o05ht": "Mais de 0,5 no 1º tempo",
    "o15": "Mais de 1,5",
    "o25": "Mais de 2,5",
    "btts": "Ambos marcam",
    "home": "Vitória do mandante",
    "draw": "Empate",
    "away": "Vitória do visitante",
}


@dataclass(frozen=True)
class Cell:
    market: str
    hits: int
    n: int
    frequency: float | None
    fair_odd: float | None
    margin: float | None  # meia-largura do intervalo de 95% (aproximação normal)
    market_probability: float | None
    market_odd: float | None
    difference: float | None  # frequência − mercado


@dataclass(frozen=True)
class MatchRow:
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
    cells: list[Cell] = field(default_factory=list)


@dataclass(frozen=True)
class LeagueAverage:
    league: str
    season: str
    games: int
    goals_per_game: float | None
    over_2_5: float | None


@dataclass(frozen=True)
class PastGame:
    """Jogo passado do ponto de vista do confronto de hoje (mandante de hoje em casa, visitante de hoje fora)."""

    kickoff_utc: datetime
    home_goals: int | None
    away_goals: int | None
    home_goals_ht: int | None
    away_goals_ht: int | None


def _outcomes(m: Match | PastGame) -> dict[str, bool | None]:
    """Resultado de cada mercado num jogo passado.

    Os jogos da amostra são do mandante de hoje **em casa** e do visitante de hoje **fora**: em ambos, "o mandante
    do jogo passado venceu" é a mesma direção de "o mandante de hoje vence". Por isso o resultado não precisa de troca.
    """
    hg, ag = int(m.home_goals or 0), int(m.away_goals or 0)
    ht = None if m.home_goals_ht is None or m.away_goals_ht is None else m.home_goals_ht + m.away_goals_ht
    total = hg + ag
    win_home, win_away = hg > ag, ag > hg
    return {
        "o05ht": None if ht is None else ht > 0,
        "o15": total > 1.5,
        "o25": total > 2.5,
        "btts": hg > 0 and ag > 0,
        "home": win_home,  # mandante de hoje venceu em casa / visitante de hoje perdeu fora
        "draw": hg == ag,
        "away": win_away,  # mandante de hoje perdeu em casa / visitante de hoje venceu fora
    }


SAME_GAME = timedelta(hours=6)  # jogo do banco e da API-Football com horários tão próximos: é o mesmo jogo


def _recent(db: Session, team_id: int, home: bool, before: datetime) -> list[Match | PastGame]:
    """Últimos 10 jogos do time em casa (ou fora) antes do apito: os do banco e, para completar, os jogos de outras
    competições trazidos da API-Football (`team_games`; times de copa). Um mesmo jogo nunca conta duas vezes."""
    column = Match.home_team_id if home else Match.away_team_id
    games: list[Match | PastGame] = list(
        db.scalars(
            select(Match)
            .where(
                column == team_id,
                Match.status == "finished",
                Match.home_goals.is_not(None),
                Match.away_goals.is_not(None),
                Match.kickoff_utc < before,
            )
            .order_by(Match.kickoff_utc.desc())
            .limit(GAMES_PER_SIDE)
        )
    )
    if len(games) >= GAMES_PER_SIDE:
        return games
    known_ids = {m.api_football_id for m in games if isinstance(m, Match) and m.api_football_id}
    known_times = [as_utc(m.kickoff_utc) for m in games]
    extra = db.scalars(
        select(TeamGame)
        .where(TeamGame.team_id == team_id, TeamGame.is_home.is_(home), TeamGame.kickoff_utc < before)
        .order_by(TeamGame.kickoff_utc.desc())
        .limit(GAMES_PER_SIDE * 2)
    )
    for g in extra:
        kickoff = as_utc(g.kickoff_utc)
        if g.fixture_id in known_ids or any(abs(kickoff - t) < SAME_GAME for t in known_times):
            continue
        # Em casa: a favor = mandante. Fora: a favor = visitante.
        hg, ag = (g.goals_for, g.goals_against) if home else (g.goals_against, g.goals_for)
        hh, ah = (g.ht_for, g.ht_against) if home else (g.ht_against, g.ht_for)
        games.append(PastGame(kickoff, hg, ag, hh, ah))
        known_times.append(kickoff)
    games.sort(key=lambda m: as_utc(m.kickoff_utc), reverse=True)
    return games[:GAMES_PER_SIDE]


def _market(book: dict[tuple[str, str, float], dict[str, float]] | None) -> dict[str, tuple[float, float]]:
    """Probabilidade sem margem e odd média do mercado, por mercado da tabela."""
    if not book:
        return {}
    result: dict[str, tuple[float, float]] = {}
    one_x_two = book.get(("market_avg", "1x2", 0.0))
    if one_x_two and set(one_x_two) == {"home", "draw", "away"}:
        keys = ["home", "draw", "away"]
        fair = fair_probabilities([one_x_two[k] for k in keys])
        for k, p in zip(keys, fair, strict=True):
            result[k] = (p, one_x_two[k])
    for line, market in ((1.5, "o15"), (2.5, "o25")):
        totals = book.get(("market_avg", "ou", line))
        if totals and set(totals) == {"over", "under"}:
            over = fair_probabilities([totals["over"], totals["under"]])[0]
            result[market] = (over, totals["over"])
    return result


def _cell(market: str, values: list[bool | None], market_data: dict[str, tuple[float, float]]) -> Cell:
    known = [v for v in values if v is not None]
    n = len(known)
    hits = sum(1 for v in known if v)
    freq = hits / n if n >= MIN_GAMES else None
    margin = 1.96 * math.sqrt(freq * (1 - freq) / n) if freq is not None and n else None
    mp, mo = market_data.get(market, (None, None))
    return Cell(
        market=market,
        hits=hits,
        n=n,
        frequency=freq,
        fair_odd=1 / freq if freq else None,
        margin=margin,
        market_probability=mp,
        market_odd=mo,
        difference=freq - mp if freq is not None and mp is not None else None,
    )


def match_row(db: Session, match: Match, home: str, away: str) -> MatchRow:
    kickoff = as_utc(match.kickoff_utc)
    home_games = _recent(db, match.home_team_id, True, kickoff)
    away_games = _recent(db, match.away_team_id, False, kickoff)
    outcomes = [_outcomes(m) for m in [*home_games, *away_games]]
    snapshot = latest_book(db, match.id)
    market_data = _market(snapshot[1] if snapshot else None)
    cells = [_cell(k, [o[k] for o in outcomes], market_data) for k in MARKETS]
    return MatchRow(
        match_id=match.id,
        league=match.league,
        kickoff_utc=kickoff,
        status=match.status,
        home=home,
        away=away,
        home_goals=match.home_goals,
        away_goals=match.away_goals,
        home_games=len(home_games),
        away_games=len(away_games),
        cells=cells,
    )


def league_averages(db: Session, leagues: Iterable[str], seasons: dict[str, str]) -> list[LeagueAverage]:
    result = []
    for league in leagues:
        season = seasons.get(league)
        if season is None:
            continue
        games = list(
            db.scalars(
                select(Match).where(
                    Match.league == league,
                    Match.season == season,
                    Match.status == "finished",
                    Match.home_goals.is_not(None),
                )
            )
        )
        totals = [int(m.home_goals or 0) + int(m.away_goals or 0) for m in games]
        result.append(
            LeagueAverage(
                league=league,
                season=season,
                games=len(totals),
                goals_per_game=sum(totals) / len(totals) if totals else None,
                over_2_5=sum(1 for t in totals if t > 2.5) / len(totals) if totals else None,
            )
        )
    return result


def table(db: Session, start: datetime, end: datetime) -> tuple[list[MatchRow], list[LeagueAverage]]:
    home, away = aliased(Team), aliased(Team)
    rows = db.execute(
        select(Match, home.name, away.name)
        .join(home, home.id == Match.home_team_id)
        .join(away, away.id == Match.away_team_id)
        .where(
            Match.league.in_(list(LEAGUES)),
            Match.kickoff_utc >= start,
            Match.kickoff_utc < end,
            or_(Match.status != "cancelled", Match.status.is_(None)),
        )
        .order_by(Match.league, Match.kickoff_utc)
    ).all()
    matches = [match_row(db, m, h, a) for m, h, a in rows]
    seasons = {m.league: m.season for m, _, _ in rows}
    return matches, league_averages(db, sorted(seasons), seasons)
