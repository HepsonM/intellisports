"""Avalia o modelo de escanteios por time (`forecasting/team_counts.py`) em walk-forward por ano.

Confere que o módulo usado pela tela Linhas reproduz o ganho da exploração (~8% sobre a média de mando da liga).

Uso: python scripts/evaluate_team_corners.py
"""

import math

import numpy as np
from sklearn.linear_model import PoissonRegressor
from sklearn.metrics import mean_poisson_deviance
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from intellisports.config import get_settings
from intellisports.forecasting import counts, team_counts
from intellisports.services import lines

TEST_YEARS = range(2019, 2027)


def main() -> None:
    factory = sessionmaker(create_engine(get_settings().database_url.get_secret_value()))
    with factory() as db:
        games = lines.load_games(db, lines.MARKETS["corners"])
        feats = lines.history_market_features(db)
    rows = team_counts.build_rows(games, feats)
    for side in team_counts.SIDES:
        rs = [r for r in rows if r.side == side]
        years = np.array([r.game.day.year for r in rs])
        y = np.array([r.target for r in rs], dtype=float)
        x = np.array(team_counts.matrix(rs))
        base = np.array([math.exp(r.x["league"]) for r in rs])
        pred = np.full(len(rs), np.nan)
        for year in TEST_YEARS:
            train, test = years < year, years == year
            if test.any():
                pred[test] = PoissonRegressor(alpha=1e-4, max_iter=800).fit(x[train], y[train]).predict(x[test])
        ok = ~np.isnan(pred)
        d0, d1 = mean_poisson_deviance(y[ok], base[ok]), mean_poisson_deviance(y[ok], pred[ok])
        alpha = lines.dispersion(y[ok], pred[ok])
        p = np.array([counts.negbin_over(m, alpha, 4.5) for m in pred[ok]])
        hit = (y[ok] > 4.5).astype(float)
        gain = 100 * (1 - d1 / d0)
        print(f"{side}: n={int(ok.sum())} | média de mando {d0:.4f} | modelo {d1:.4f} | ganho {gain:.1f}% "
              f"| α {alpha:.3f} | P(+4,5) prevista {p.mean():.3f} × real {hit.mean():.3f}")  # fmt: skip


if __name__ == "__main__":
    main()
