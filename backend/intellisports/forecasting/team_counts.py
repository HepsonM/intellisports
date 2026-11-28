"""Contagem de cada time (escanteios do mandante e do visitante), só com jogos anteriores.

Na revisão de 27/11/2026 (`scripts/explore_corners_model.py`), o total de escanteios ficou no teto (~1% melhor que
a média da liga), mas os escanteios de cada time ganharam 8% com a força relativa do mercado: o favorito pressiona e
ganha escanteios, o azarão cede. Este molde prevê o lado de um time.

Fatores de um lado (todos em log da razão para a média, 0 = média):
- média de mando da liga (escanteios do mandante ou do visitante nos últimos 380 jogos da competição);
- o que o time faz e o que o adversário cede (últimos 20 jogos, qualquer competição, encolhidos);
- chutes que o time faz e que o adversário deixa fazer;
- o que o time faz no mesmo mando e o que o adversário cede no mando oposto (últimos 10);
- força relativa pelo mercado: log(chance do time ÷ chance do adversário), sem margem;
- jogo aberto pelo mercado: chance de mais de 2,5 gols, em log-odds.

Competição sem histórico próprio (copa): a média de mando vem das ligas nacionais dos dois times.
"""

import math
from collections import defaultdict, deque
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field

from intellisports.forecasting.counts import CountGame, RefereeNames

TEAM_GAMES = 20
VENUE_GAMES = 10
PRIOR = 5.0
VENUE_PRIOR = 4.0
LEAGUE_GAMES = 380
MIN_LEAGUE_GAMES = 100
SIDES = ("home", "away")
FEATURES = ("league", "for", "opp_against", "aux", "opp_aux_drawn", "venue_for", "venue_opp_against", "sup", "open")
REFEREE_PRIOR = 10.0  # o mesmo do modelo do total (`counts.py`)


def features(referee: bool = False) -> tuple[str, ...]:
    """Fatores do modelo; nos cartões, mais o árbitro (média de cartões por jogo dele ÷ a da liga)."""
    return (*FEATURES, "referee") if referee else FEATURES


@dataclass(frozen=True)
class MarketFeatures:
    """Do mercado pré-jogo, sem margem: força relativa do mandante (log da razão das chances) e jogo aberto."""

    sup: float = 0.0
    open: float = 0.0


@dataclass
class SideRow:
    game: CountGame
    side: str  # home | away
    x: dict[str, float]
    league_mean: float  # média de mando da liga para este lado
    league_from: tuple[str, ...] = ()
    referee_games: int = 0

    @property
    def target(self) -> int:
        return self.game.home_n if self.side == "home" else self.game.away_n


@dataclass
class _Team:
    games: deque[tuple[int, int, int | None, int | None]] = field(default_factory=lambda: deque(maxlen=TEAM_GAMES))
    at_home: deque[tuple[int, int]] = field(default_factory=lambda: deque(maxlen=VENUE_GAMES))
    away: deque[tuple[int, int]] = field(default_factory=lambda: deque(maxlen=VENUE_GAMES))


def _shrunk(values: Sequence[float], prior_mean: float, prior: float) -> float:
    return (sum(values) + prior * prior_mean) / (len(values) + prior)


def _ratio(value: float, base: float) -> float:
    return math.log(max(value, 0.05) / max(base, 0.05))


def build_rows(games: list[CountGame], market: dict[int, MarketFeatures], referee: bool = False) -> list[SideRow]:
    """Duas linhas por jogo (mandante e visitante), só com os jogos de dias anteriores."""
    return list(iter_rows(games, market, referee))


def iter_rows(games: list[CountGame], market: dict[int, MarketFeatures], referee: bool = False) -> Iterator[SideRow]:
    """Como `build_rows`, uma linha por vez: a projeção guarda só os números do treino (memória do coletor)."""
    games = sorted(games, key=lambda g: (g.day, g.match_id))
    league_sides: dict[str, deque[tuple[int, int]]] = defaultdict(lambda: deque(maxlen=LEAGUE_GAMES))
    league_aux: dict[str, deque[int]] = defaultdict(lambda: deque(maxlen=LEAGUE_GAMES))
    teams: dict[int, _Team] = defaultdict(_Team)
    domestic: dict[int, str] = {}
    referees: dict[tuple[str, ...], list[int]] = defaultdict(list)
    names = RefereeNames()
    i = 0
    while i < len(games):
        day = games[i].day
        batch = []
        while i < len(games) and games[i].day == day:
            batch.append(games[i])
            i += 1
        for g in batch:
            sources: tuple[str, ...] = ()
            if len(league_sides[g.league]) >= MIN_LEAGUE_GAMES:
                pools = [g.league]
            else:
                pools = sorted({lg for t in (g.home, g.away) if (lg := domestic.get(t))})
                if not pools:
                    continue
                sources = tuple(pools)
            home_mean = sum(sum(h for h, _ in league_sides[lg]) / len(league_sides[lg]) for lg in pools) / len(pools)
            away_mean = sum(sum(a for _, a in league_sides[lg]) / len(league_sides[lg]) for lg in pools) / len(pools)
            if g.neutral:  # campo neutro: os dois lados com a média entre mando e visita
                home_mean = away_mean = (home_mean + away_mean) / 2
            per_team = (home_mean + away_mean) / 2
            aux_pools = [league_aux[lg] for lg in pools if len(league_aux[lg]) >= MIN_LEAGUE_GAMES]
            aux_mean = sum(sum(a) / len(a) for a in aux_pools) / len(aux_pools) / 2 if aux_pools else None
            mk = market.get(g.match_id, MarketFeatures())
            ref_x, ref_n = 0.0, 0
            if referee and g.referee:
                total_mean = home_mean + away_mean
                found = referees[names.key(g.league, g.referee)]
                ref_n = len(found)
                ref_x = _ratio(_shrunk(found, total_mean, REFEREE_PRIOR), total_mean)
            for side in SIDES:
                me, opp = (g.home, g.away) if side == "home" else (g.away, g.home)
                mean = home_mean if side == "home" else away_mean
                mine, theirs = teams[me], teams[opp]
                x: dict[str, float] = {"league": math.log(max(mean, 0.05))}
                x["for"] = _ratio(_shrunk([h[0] for h in mine.games], per_team, PRIOR), per_team)
                x["opp_against"] = _ratio(_shrunk([h[1] for h in theirs.games], per_team, PRIOR), per_team)
                if aux_mean:
                    made = [h[2] for h in mine.games if h[2] is not None]
                    drawn = [h[3] for h in theirs.games if h[3] is not None]
                    x["aux"] = _ratio(_shrunk(made, aux_mean, PRIOR), aux_mean)
                    x["opp_aux_drawn"] = _ratio(_shrunk(drawn, aux_mean, PRIOR), aux_mean)
                else:
                    x["aux"] = x["opp_aux_drawn"] = 0.0
                venue_mine = mine.at_home if side == "home" else mine.away
                venue_theirs = theirs.away if side == "home" else theirs.at_home
                if g.neutral:  # campo neutro: o que o time faz em casa ou fora não vale
                    x["venue_for"] = x["venue_opp_against"] = 0.0
                else:
                    x["venue_for"] = _ratio(_shrunk([v[0] for v in venue_mine], mean, VENUE_PRIOR), mean)
                    x["venue_opp_against"] = _ratio(_shrunk([v[1] for v in venue_theirs], mean, VENUE_PRIOR), mean)
                x["sup"] = mk.sup if side == "home" else -mk.sup
                x["open"] = mk.open
                if referee:
                    x["referee"] = ref_x
                yield SideRow(g, side, x, mean, sources, ref_n)
        for g in batch:
            if g.pending:
                continue
            league_sides[g.league].append((g.home_n, g.away_n))
            if g.home_aux is not None and g.away_aux is not None:
                league_aux[g.league].append(g.home_aux + g.away_aux)
            if len(league_sides[g.league]) >= MIN_LEAGUE_GAMES:
                domestic[g.home] = domestic[g.away] = g.league
            teams[g.home].games.append((g.home_n, g.away_n, g.home_aux, g.away_aux))
            teams[g.away].games.append((g.away_n, g.home_n, g.away_aux, g.home_aux))
            teams[g.home].at_home.append((g.home_n, g.away_n))
            teams[g.away].away.append((g.away_n, g.home_n))
            if referee and g.referee:
                key = names.key(g.league, g.referee)
                names.add(g.league, key)
                referees[key].append(g.home_n + g.away_n)


def matrix(rows: list[SideRow], feats: tuple[str, ...] = FEATURES) -> list[list[float]]:
    return [[r.x[f] for f in feats] for r in rows]


def market_features(prices_1x2: dict[str, float] | None, prices_ou25: dict[str, float] | None) -> MarketFeatures:
    """Força relativa e jogo aberto a partir das odds (média das casas), sem margem."""
    sup = opened = 0.0
    if prices_1x2 and all(prices_1x2.get(k) for k in ("home", "draw", "away")):
        inv = {k: 1 / prices_1x2[k] for k in ("home", "draw", "away")}
        sup = math.log(inv["home"] / inv["away"])
    if prices_ou25 and prices_ou25.get("over") and prices_ou25.get("under"):
        po = (1 / prices_ou25["over"]) / (1 / prices_ou25["over"] + 1 / prices_ou25["under"])
        opened = math.log(po / (1 - po))
    return MarketFeatures(sup, opened)
