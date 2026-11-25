"""Elo para futebol, com probabilidades de 1X2 por regressão logística ordinal.

Rating (estilo World Football Elo, eloratings.net):
- esperado do mandante: E = 1 / (1 + 10^(−(R_casa + H − R_fora) / 400)), com H = vantagem de jogar em casa;
- depois do jogo: R += K × G × (resultado − E), resultado 1 / 0,5 / 0 e G = peso pelo saldo de gols
  (1 para 0 ou 1 gol de diferença, 1,5 para 2, (11 + saldo) / 8 para 3 ou mais);
- na virada de temporada, cada rating volta 1/3 do caminho até a média da liga (elencos mudam);
- time que acabou de subir (ou que volta depois de ter caído) entra com a média dos 3 piores ratings da temporada
  anterior (os rebaixados, ou perto deles), não com a média geral, que o superestimaria.

Probabilidades: o Elo só dá a diferença de força. A tradução para casa/empate/fora é uma regressão logística
ordinal na diferença (com a vantagem de casa), ajustada **só com jogos já disputados** e reajustada a cada 200 jogos
novos. Hiperparâmetros (K = 20, H = 65, regressão de 1/3) fixos, da literatura.
"""

import math
from collections import defaultdict

import numpy as np
from scipy.optimize import minimize

from intellisports.evaluation.dataset import MatchInfo, MatchResult
from intellisports.evaluation.forecast import Forecast

INITIAL_RATING = 1500.0
NEWCOMER_FALLBACK = -100.0  # sem rebaixados conhecidos: média da liga menos 100
MIN_HISTORY_FOR_FIT = 300
REFIT_EVERY = 200
MAX_HISTORY = 3000  # a regressão usa os jogos mais recentes


def _goal_weight(diff: int) -> float:
    diff = abs(diff)
    if diff <= 1:
        return 1.0
    if diff == 2:
        return 1.5
    return (11 + diff) / 8


def _ordered_logit(x: np.ndarray, cuts: tuple[float, float], scale: float) -> np.ndarray:
    """P(fora), P(empate), P(casa) para cada diferença de rating x (em centenas de pontos)."""
    low, high = cuts
    p_away = 1 / (1 + np.exp(-(low - scale * x)))
    p_not_home = 1 / (1 + np.exp(-(high - scale * x)))
    return np.stack([p_away, p_not_home - p_away, 1 - p_not_home], axis=-1)


class EloModel:
    def __init__(self, k: float = 20.0, home_advantage: float = 65.0, season_regression: float = 1 / 3) -> None:
        self.k = k
        self.home_advantage = home_advantage
        self.season_regression = season_regression
        self.ratings: dict[str, dict[int, float]] = defaultdict(dict)  # liga -> time -> rating
        self.season_of: dict[str, str] = {}  # liga -> temporada corrente
        self.teams_in_season: dict[tuple[str, str], set[int]] = defaultdict(set)
        self.previous_teams: dict[str, set[int]] = {}
        self.newcomer: dict[str, float] = {}
        self.history: list[tuple[float, int]] = []  # (diferença em centenas, resultado 0/1/2)
        self.params: tuple[tuple[float, float], float] | None = None
        self._since_fit = 0

    # --- ratings ----------------------------------------------------------------------------------------------------

    def _start_season(self, league: str, season: str) -> None:
        previous = self.season_of.get(league)
        self.season_of[league] = season
        ratings = self.ratings[league]
        if previous is None or not ratings:
            return
        last_teams = [t for t in self.teams_in_season[(league, previous)] if t in ratings]
        mean = float(np.mean([ratings[t] for t in last_teams])) if last_teams else INITIAL_RATING
        for team in ratings:
            ratings[team] += (mean - ratings[team]) * self.season_regression
        # Quem sobe herda a média dos 3 piores da temporada anterior (os rebaixados, ou perto deles).
        worst = sorted(ratings[t] for t in last_teams)[:3]
        self.newcomer[league] = float(np.mean(worst)) if worst else mean + NEWCOMER_FALLBACK
        self.previous_teams[league] = set(last_teams)

    def _rating(self, info: MatchInfo, team: int) -> float:
        league = info.league
        if self.season_of.get(league) != info.season:
            self._start_season(league, info.season)
        current = self.teams_in_season[(league, info.season)]
        ratings = self.ratings[league]
        if team not in current:
            current.add(team)
            previous = self.previous_teams.get(league)
            # Time novo na liga, ou que volta depois de ter caído: o rating antigo não vale mais.
            if team not in ratings or (previous is not None and team not in previous):
                ratings[team] = self.newcomer.get(league, INITIAL_RATING)
        return ratings[team]

    def _difference(self, info: MatchInfo) -> float:
        home = self._rating(info, info.home_team_id)
        away = self._rating(info, info.away_team_id)
        return (home + self.home_advantage - away) / 100.0

    # --- probabilidades ---------------------------------------------------------------------------------------------

    def _fit(self) -> None:
        data = np.array(self.history[-MAX_HISTORY:])
        x, y = data[:, 0], data[:, 1].astype(int)

        def loss(theta: np.ndarray) -> float:
            low, gap, scale = theta
            probs = _ordered_logit(x, (low, low + math.exp(gap)), scale)
            return float(-np.log(np.clip(probs[np.arange(len(y)), y], 1e-12, None)).sum())

        start = (
            np.array([-0.7, math.log(1.0), 0.4])
            if self.params is None
            else np.array([self.params[0][0], math.log(self.params[0][1] - self.params[0][0]), self.params[1]])
        )
        result = minimize(loss, start, method="Nelder-Mead", options={"xatol": 1e-4, "fatol": 1e-4, "maxiter": 2000})
        low, gap, scale = result.x
        self.params = ((float(low), float(low + math.exp(gap))), float(scale))

    def predict(self, match: MatchInfo) -> Forecast | None:
        if self.params is None:
            return None  # ainda sem jogos suficientes para traduzir rating em probabilidade
        x = np.array([self._difference(match)])
        away, draw, home = _ordered_logit(x, self.params[0], self.params[1])[0]
        return Forecast(probabilities={("1x2", 0.0): {"home": float(home), "draw": float(draw), "away": float(away)}})

    def update(self, result: MatchResult) -> None:
        info = result.info
        diff = self._difference(info)
        outcome = 2 if result.home_goals > result.away_goals else 1 if result.home_goals == result.away_goals else 0
        self.history.append((diff, outcome))
        self._since_fit += 1
        if len(self.history) >= MIN_HISTORY_FOR_FIT and (self.params is None or self._since_fit >= REFIT_EVERY):
            self._fit()
            self._since_fit = 0

        expected = 1 / (1 + 10 ** (-diff / 4))  # diff está em centenas de pontos
        score = outcome / 2
        change = self.k * _goal_weight(result.home_goals - result.away_goals) * (score - expected)
        ratings = self.ratings[info.league]
        ratings[info.home_team_id] += change
        ratings[info.away_team_id] -= change
