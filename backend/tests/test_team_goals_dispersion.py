"""Modelo 5: a dispersão e o fator comum saem só do treino e engordam a cauda do total de gols."""

import numpy as np

from intellisports.forecasting import grid_markets
from intellisports.forecasting.team_goals import TeamGoalsModel


class _Const:
    def __init__(self, mu: float) -> None:
        self.mu = mu

    def predict(self, x: np.ndarray) -> np.ndarray:
        return np.full(len(x), self.mu)


def test_moments_recover_overdispersion_and_common_factor():
    rng = np.random.default_rng(5)
    n = 20000
    shared = rng.gamma(1 / 0.08, 0.08, n)  # fator comum dos dois times, média 1
    home = rng.poisson(1.5 * shared * rng.gamma(1 / 0.05, 0.05, n))
    away = rng.poisson(1.1 * shared * rng.gamma(1 / 0.05, 0.05, n))
    model = TeamGoalsModel(dispersion=True)
    model.models = {"home": _Const(1.5), "away": _Const(1.1)}
    model.rows = {"home": [[0.0]] * n, "away": [[0.0]] * n}
    model.targets = {"home": list(map(float, home)), "away": list(map(float, away))}
    model._fit_dispersion()
    assert 0.1 < model.alpha["home"] < 0.18 and 0.1 < model.alpha["away"] < 0.18  # 0,08 comum + 0,05 próprio
    assert model.sigma < -0.2  # c ≈ 0,08 → σ ≈ −0,28


def test_no_dispersion_keeps_poisson_and_fatter_tail_with_it():
    plain = TeamGoalsModel()
    assert plain.alpha == {"home": 0.0, "away": 0.0} and plain.sigma == 0.0
    poisson = grid_markets.matrix(1.5, 0.0, 1.1, 0.0, 0.0, 11)
    fat = grid_markets.matrix(1.5, 0.12, 1.1, 0.12, -0.28, 11)
    over = lambda g: grid_markets.won_lost(g, "ou", 3.5, "over")[0]  # noqa: E731
    assert over(fat) > over(poisson)
