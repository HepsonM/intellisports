"""Dixon-Coles (1997): gols como Poisson, força de ataque e defesa por time, correção para placares baixos e peso
maior para jogos recentes.

- Gols do mandante ~ Poisson(λ), λ = exp(γ + ataque_casa + defesa_fora); do visitante ~ Poisson(μ),
  μ = exp(ataque_fora + defesa_casa). γ é a vantagem de jogar em casa (mais o nível de gols da liga); defesa positiva
  = sofre mais gols.
- Correção τ de Dixon-Coles para 0×0, 1×0, 0×1 e 1×1 (o Poisson independente erra a frequência desses placares),
  com o parâmetro ρ.
- Peso de cada jogo antigo: exp(−ξ × dias), ξ = 0,0018 por dia (o valor do artigo original, 0,0065 por meia-semana):
  um jogo de um ano atrás pesa ~0,5. Janela de 3 anos.
- Ajuste em dois passos, por liga, refeito a cada momento de decisão com os jogos já disputados: (1) Poisson
  ponderado com penalidade leve (ridge) puxando cada time para a sua referência; (2) ρ por máxima verossimilhança com
  λ e μ fixos. É a aproximação usual; o ajuste conjunto mudaria pouco e seria bem mais lento.
- Time sem histórico recente na liga (acabou de subir): a referência dele é a força média dos 3 piores times da
  temporada anterior, não a média da liga.

A previsão é a matriz de placares (0 a 10 gols de cada lado), de onde saem 1X2, mais/menos e handicap asiático.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

import numpy as np
from scipy.optimize import minimize, minimize_scalar
from scipy.stats import poisson

from intellisports.evaluation.dataset import MatchInfo, MatchResult
from intellisports.evaluation.forecast import Forecast

MAX_GOALS = 10
MIN_MATCHES = 150


@dataclass(frozen=True)
class _Game:
    when: datetime
    home: int
    away: int
    home_goals: int
    away_goals: int


@dataclass(frozen=True)
class _Fit:
    gamma: float
    attack: dict[int, float]
    defence: dict[int, float]
    rho: float


def tau(x: np.ndarray, y: np.ndarray, lam: np.ndarray, mu: np.ndarray, rho: float) -> np.ndarray:
    """Fator de correção de Dixon-Coles; 1 fora dos quatro placares baixos."""
    result = np.ones_like(lam)
    result = np.where((x == 0) & (y == 0), 1 - lam * mu * rho, result)
    result = np.where((x == 0) & (y == 1), 1 + lam * rho, result)
    result = np.where((x == 1) & (y == 0), 1 + mu * rho, result)
    return np.where((x == 1) & (y == 1), 1 - rho, result)


def score_matrix(lam: float, mu: float, rho: float) -> np.ndarray:
    goals = np.arange(MAX_GOALS + 1)
    matrix = np.outer(poisson.pmf(goals, lam), poisson.pmf(goals, mu))
    matrix[0, 0] *= 1 - lam * mu * rho
    matrix[0, 1] *= 1 + lam * rho
    matrix[1, 0] *= 1 + mu * rho
    matrix[1, 1] *= 1 - rho
    matrix = np.clip(matrix, 0.0, None)
    normalized: np.ndarray = matrix / matrix.sum()
    return normalized


class DixonColesModel:
    def __init__(self, xi: float = 0.0018, window_days: int = 3 * 365, ridge: float = 2.0) -> None:
        self.xi = xi
        self.window_days = window_days
        self.ridge = ridge
        self.games: dict[str, list[_Game]] = defaultdict(list)
        self.fits: dict[str, tuple[datetime, _Fit | None]] = {}
        self.season_of: dict[str, str] = {}
        self.teams_in_season: dict[tuple[str, str], set[int]] = defaultdict(set)
        self.previous_teams: dict[str, set[int]] = {}
        self.newcomer_prior: dict[str, tuple[float, float]] = {}

    # --- temporadas e times novos ------------------------------------------------------------------------------------

    def _observe(self, info: MatchInfo) -> None:
        league = info.league
        if self.season_of.get(league) != info.season:
            previous = self.season_of.get(league)
            self.season_of[league] = info.season
            if previous is not None:
                last_teams = self.teams_in_season[(league, previous)]
                self.previous_teams[league] = set(last_teams)
                last_fit = self.fits.get(league, (None, None))[1]
                if last_fit is not None:
                    strength = sorted(
                        (last_fit.attack.get(t, 0.0) - last_fit.defence.get(t, 0.0), t) for t in last_teams
                    )
                    worst = [t for _, t in strength[:3]]
                    self.newcomer_prior[league] = (
                        float(np.mean([last_fit.attack.get(t, 0.0) for t in worst])),
                        float(np.mean([last_fit.defence.get(t, 0.0) for t in worst])),
                    )
        self.teams_in_season[(league, info.season)].update((info.home_team_id, info.away_team_id))

    def _prior(self, league: str, team: int) -> tuple[float, float]:
        previous = self.previous_teams.get(league)
        if previous is not None and team not in previous and league in self.newcomer_prior:
            return self.newcomer_prior[league]
        return 0.0, 0.0

    # --- ajuste ------------------------------------------------------------------------------------------------------

    def _fit(self, league: str, moment: datetime, teams_needed: set[int]) -> _Fit | None:
        games = [g for g in self.games[league] if 0 <= (moment - g.when).days <= self.window_days]
        if len(games) < MIN_MATCHES:
            return None
        teams = sorted({g.home for g in games} | {g.away for g in games} | teams_needed)
        index = {t: i for i, t in enumerate(teams)}
        n = len(teams)
        home = np.array([index[g.home] for g in games])
        away = np.array([index[g.away] for g in games])
        x = np.array([g.home_goals for g in games], dtype=float)
        y = np.array([g.away_goals for g in games], dtype=float)
        weights = np.exp(-self.xi * np.array([(moment - g.when).days for g in games], dtype=float))
        priors = np.array([self._prior(league, t) for t in teams])  # (ataque, defesa) de referência
        prior_attack, prior_defence = priors[:, 0], priors[:, 1]

        def objective(theta: np.ndarray) -> tuple[float, np.ndarray]:
            gamma, attack, defence = theta[0], theta[1 : n + 1], theta[n + 1 :]
            log_lam = gamma + attack[home] + defence[away]
            log_mu = attack[away] + defence[home]
            lam, mu = np.exp(log_lam), np.exp(log_mu)
            loglik = np.sum(weights * (x * log_lam - lam + y * log_mu - mu))
            penalty = self.ridge * (np.sum((attack - prior_attack) ** 2) + np.sum((defence - prior_defence) ** 2))
            rx, ry = weights * (x - lam), weights * (y - mu)
            grad_gamma = rx.sum()
            grad_attack = np.bincount(home, rx, n) + np.bincount(away, ry, n) - 2 * self.ridge * (attack - prior_attack)
            grad_defence = (
                np.bincount(away, rx, n) + np.bincount(home, ry, n) - 2 * self.ridge * (defence - prior_defence)
            )
            gradient = np.concatenate([[grad_gamma], grad_attack, grad_defence])
            return float(-(loglik - penalty)), -gradient

        start = np.concatenate([[0.25], prior_attack, prior_defence])
        result = minimize(objective, start, jac=True, method="L-BFGS-B")
        gamma, attack, defence = result.x[0], result.x[1 : n + 1], result.x[n + 1 :]
        lam = np.exp(gamma + attack[home] + defence[away])
        mu = np.exp(attack[away] + defence[home])

        def rho_loss(rho: float) -> float:
            return float(-np.sum(weights * np.log(np.clip(tau(x, y, lam, mu, rho), 1e-12, None))))

        rho = minimize_scalar(rho_loss, bounds=(-0.2, 0.2), method="bounded").x
        return _Fit(
            gamma=float(gamma),
            attack={t: float(attack[i]) for t, i in index.items()},
            defence={t: float(defence[i]) for t, i in index.items()},
            rho=float(rho),
        )

    # --- protocolo do motor ------------------------------------------------------------------------------------------

    def predict(self, match: MatchInfo) -> Forecast | None:
        self._observe(match)
        league = match.league
        cached = self.fits.get(league)
        if cached is None or cached[0] != match.decision_utc:
            needed = self.teams_in_season[(league, match.season)]
            self.fits[league] = (match.decision_utc, self._fit(league, match.decision_utc, set(needed)))
        fit = self.fits[league][1]
        if fit is None:
            return None
        home, away = match.home_team_id, match.away_team_id
        prior_home, prior_away = self._prior(league, home), self._prior(league, away)
        lam = float(np.exp(fit.gamma + fit.attack.get(home, prior_home[0]) + fit.defence.get(away, prior_away[1])))
        mu = float(np.exp(fit.attack.get(away, prior_away[0]) + fit.defence.get(home, prior_home[1])))
        return Forecast(score_matrix=score_matrix(lam, mu, fit.rho))

    def update(self, result: MatchResult) -> None:
        info = result.info
        self._observe(info)
        self.games[info.league].append(
            _Game(info.kickoff_utc, info.home_team_id, info.away_team_id, result.home_goals, result.away_goals)
        )
