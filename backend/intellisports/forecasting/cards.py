"""Cartões esperados num jogo, a partir de times, confronto, confronto direto e árbitro (estudo, sem odds).

Alvo: cartões na conta da casa (amarelo 1, vermelho 2; ver `alerts.CARD_POINTS`).

Fatores, todos calculados só com jogos de datas anteriores (sem vazamento):
- média da liga (últimos 380 jogos da competição);
- cartões que cada time recebe e que os adversários recebem contra ele (últimos 20 jogos, de qualquer competição do
  banco, encolhidos para a média da liga quando há poucos jogos);
- faltas que cada time comete e sofre (estilo: time que faz muita falta contra time que sofre muita falta);
- árbitro: média dos jogos que ele apitou, encolhida para a média da liga (10 jogos de peso);
- confronto direto: média das últimas 6 vezes que os dois se enfrentaram, encolhida (3 jogos de peso).

Cada fator entra como log da razão para a média da liga; uma regressão de Poisson aprende o peso de cada um. Isso é
construção do modelo (exploratório): a prova de valor, contra a odd e com pré-registro, vem depois e soma no N.
"""

import math
import re
import unicodedata
from collections import defaultdict, deque
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date

TEAM_GAMES = 20
TEAM_PRIOR = 5.0  # jogos de peso da média da liga no encolhimento dos times
REFEREE_PRIOR = 10.0
H2H_GAMES = 6
H2H_PRIOR = 3.0
LEAGUE_GAMES = 380
MIN_LEAGUE_GAMES = 100  # antes disso, a média da liga ainda não é confiável: o jogo fica fora


@dataclass(frozen=True)
class CardGame:
    match_id: int
    league: str
    day: date
    home: int
    away: int
    home_cards: int  # na conta da casa (amarelo 1, vermelho 2); −1 = jogo a prever
    away_cards: int
    home_fouls: int | None
    away_fouls: int | None
    referee: str | None

    @property
    def total(self) -> int:
        return self.home_cards + self.away_cards


FEATURES = (
    "league",
    "home_for",
    "away_for",
    "home_against",
    "away_against",
    "home_fouls",
    "away_fouls_drawn",
    "away_fouls",
    "home_fouls_drawn",
    "referee",
    "h2h",
)


@dataclass
class Row:
    game: CardGame
    x: dict[str, float]  # log da razão para a média da liga (0 = média)
    league_mean: float
    referee_games: int
    h2h_games: int


@dataclass
class _Team:
    games: deque[tuple[int, int, int | None, int | None]] = field(default_factory=lambda: deque(maxlen=TEAM_GAMES))


def card_points(yellow: int, red: int) -> int:
    return yellow + 2 * red


def _shrunk(values: Iterable[float], prior_mean: float, prior: float) -> tuple[float, int]:
    vals = list(values)
    return (sum(vals) + prior * prior_mean) / (len(vals) + prior), len(vals)


class RefereeNames:
    """Um árbitro, um nome. A fonte escreve o mesmo árbitro de vários jeitos ("Bruno Arleu de Araujo", "Bruno Arleu
    de Araújo", "Bruno Arleu"): sem acento e sem pontuação, e a forma curta vale pelo nome conhecido da mesma liga de
    que ela é o começo, se houver um só."""

    def __init__(self) -> None:
        self.by_league: dict[str, set[tuple[str, ...]]] = defaultdict(set)

    @staticmethod
    def tokens(name: str) -> tuple[str, ...]:
        text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
        return tuple(t for t in re.split(r"[^a-z]+", text) if t)

    def key(self, league: str, name: str) -> tuple[str, ...]:
        tokens = self.tokens(name)
        known = self.by_league[league]
        if tokens in known or len(tokens) < 2:
            return tokens
        related = [
            k for k in known if min(len(k), len(tokens)) >= 2 and (k[: len(tokens)] == tokens or tokens[: len(k)] == k)
        ]
        return related[0] if len(related) == 1 else tokens

    def add(self, league: str, key: tuple[str, ...]) -> None:
        self.by_league[league].add(key)


def _log_ratio(value: float, base: float) -> float:
    return math.log(max(value, 0.05) / max(base, 0.05))


def build_rows(games: list[CardGame]) -> list[Row]:
    """Linhas com os fatores de cada jogo, usando só os jogos de dias anteriores (o mesmo dia não conta)."""
    games = sorted(games, key=lambda g: (g.day, g.match_id))
    league_totals: dict[str, deque[int]] = defaultdict(lambda: deque(maxlen=LEAGUE_GAMES))
    league_fouls: dict[str, deque[int]] = defaultdict(lambda: deque(maxlen=LEAGUE_GAMES))
    teams: dict[int, _Team] = defaultdict(_Team)
    referees: dict[tuple[str, ...], list[int]] = defaultdict(list)
    names = RefereeNames()
    h2h: dict[frozenset[int], deque[int]] = defaultdict(lambda: deque(maxlen=H2H_GAMES))
    rows: list[Row] = []
    i = 0
    while i < len(games):
        day = games[i].day
        same_day = []
        while i < len(games) and games[i].day == day:
            same_day.append(games[i])
            i += 1
        for g in same_day:
            totals = league_totals[g.league]
            if len(totals) < MIN_LEAGUE_GAMES:
                continue
            mean = sum(totals) / len(totals)
            per_team = mean / 2
            fouls = league_fouls[g.league]
            foul_mean = sum(fouls) / len(fouls) / 2 if len(fouls) >= MIN_LEAGUE_GAMES else None
            x: dict[str, float] = {"league": math.log(mean)}
            for side, team_id in (("home", g.home), ("away", g.away)):
                hist = teams[team_id].games
                given, _ = _shrunk((h[0] for h in hist), per_team, TEAM_PRIOR)
                taken, _ = _shrunk((h[1] for h in hist), per_team, TEAM_PRIOR)
                x[f"{side}_for"] = _log_ratio(given, per_team)
                x[f"{side}_against"] = _log_ratio(taken, per_team)
                if foul_mean:
                    committed, _ = _shrunk((h[2] for h in hist if h[2] is not None), foul_mean, TEAM_PRIOR)
                    drawn, _ = _shrunk((h[3] for h in hist if h[3] is not None), foul_mean, TEAM_PRIOR)
                    x[f"{side}_fouls"] = _log_ratio(committed, foul_mean)
                    x[f"{side}_fouls_drawn"] = _log_ratio(drawn, foul_mean)
                else:
                    x[f"{side}_fouls"] = x[f"{side}_fouls_drawn"] = 0.0
            ref = names.key(g.league, g.referee) if g.referee else None
            ref_mean, ref_n = _shrunk(referees[ref], mean, REFEREE_PRIOR) if ref else (mean, 0)
            x["referee"] = _log_ratio(ref_mean, mean)
            pair = h2h[frozenset((g.home, g.away))]
            h2h_mean, h2h_n = _shrunk(pair, mean, H2H_PRIOR)
            x["h2h"] = _log_ratio(h2h_mean, mean)
            rows.append(Row(g, x, mean, ref_n, h2h_n))
        for g in same_day:  # o dia só entra no histórico depois de todos os jogos dele
            if g.home_cards < 0:
                continue  # jogo a prever (sem resultado): ganha fatores, mas não entra no histórico
            league_totals[g.league].append(g.total)
            if g.home_fouls is not None and g.away_fouls is not None:
                league_fouls[g.league].append(g.home_fouls + g.away_fouls)
            teams[g.home].games.append((g.home_cards, g.away_cards, g.home_fouls, g.away_fouls))
            teams[g.away].games.append((g.away_cards, g.home_cards, g.away_fouls, g.home_fouls))
            if g.referee:
                ref = names.key(g.league, g.referee)
                names.add(g.league, ref)
                referees[ref].append(g.total)
            h2h[frozenset((g.home, g.away))].append(g.total)
    return rows


def matrix(rows: list[Row], features: tuple[str, ...]) -> list[list[float]]:
    return [[r.x[f] for f in features] for r in rows]


def poisson_over(lam: float, line: float) -> float:
    """P(total > linha) numa Poisson de média `lam` (linha com meio: 4,5 → 5 ou mais)."""
    k = math.floor(line)
    cdf = sum(math.exp(-lam) * lam**j / math.factorial(j) for j in range(k + 1))
    return 1.0 - cdf


def negbin_over(lam: float, alpha: float, line: float) -> float:
    """P(total > linha) numa binomial negativa (variância = λ + α·λ²): cartões variam mais que a Poisson."""
    if alpha <= 1e-9:
        return poisson_over(lam, line)
    r = 1.0 / alpha
    p = r / (r + lam)
    k = math.floor(line)
    cdf, term = 0.0, p**r
    for j in range(k + 1):
        cdf += term
        term *= (j + r) / (j + 1) * (1 - p)
    return 1.0 - cdf
