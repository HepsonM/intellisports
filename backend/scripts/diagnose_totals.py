"""Diagnóstico do total de uma base (gols, cartões): chance prevista × real de passar de cada linha, fora da amostra.

Usa as mesmas previsões walk-forward de `evaluate_corners_handicap.py` e a matriz dos dois times com o σ em uso.
Mostra também o total pela média da liga e, nos anos com odds de pré-fechamento (gols, 2,5), a casa sem margem.

Uso: python scripts/diagnose_totals.py goals|cards
"""

import sys

import numpy as np
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from intellisports.config import get_settings
from intellisports.forecasting import grid_markets, team_counts
from intellisports.services import grid_lines, lines

sys.path.insert(0, "/app/scripts")
sys.argv = [sys.argv[0], *sys.argv[1:2]]
from evaluate_corners_handicap import predictions  # noqa: E402

BASE = sys.argv[1] if len(sys.argv) > 1 else "goals"
TOTAL_LINES = {"goals": (0.5, 1.5, 2.5, 3.5, 4.5, 5.5), "cards": (1.5, 2.5, 3.5, 4.5, 5.5, 6.5, 7.5)}[BASE]
SIDE_LINES = {"goals": (0.5, 1.5, 2.5, 3.5), "cards": (0.5, 1.5, 2.5, 3.5, 4.5)}[BASE]


def main() -> None:
    factory = sessionmaker(create_engine(get_settings().database_url.get_secret_value()))
    with factory() as db:
        games = lines.load_games(db, lines.TEAM_BASES[BASE])
        feats = lines.history_market_features(db)
    rows = team_counts.build_rows(games, feats, BASE == "cards")
    home, away = predictions(rows, "home"), predictions(rows, "away")
    ids = [i for i in sorted(set(home) & set(away)) if home[i][3] >= 2022]
    lh = np.array([home[i][0] for i in ids])
    la = np.array([away[i][0] for i in ids])
    yh = np.array([home[i][2] for i in ids])
    ya = np.array([away[i][2] for i in ids])
    ah, aa = lines.dispersion(yh, lh), lines.dispersion(ya, la)
    print(f"{BASE}: {len(ids)} jogos 2022–2026 | α mandante {ah:.3f}, visitante {aa:.3f}")
    print(f"médias: prevista {lh.mean():.3f} + {la.mean():.3f} | real {yh.mean():.3f} + {ya.mean():.3f}")
    total = yh + ya
    print(f"variância do total: real {total.var():.3f}")
    for sigma in sorted({0.0, grid_lines.SIGMA[BASE], -0.1, -0.2, -0.3}):
        over = np.zeros((len(ids), len(TOTAL_LINES)))
        var = 0.0
        for i in range(len(ids)):
            grid = grid_markets.matrix(lh[i], ah, la[i], aa, sigma, grid_lines.GRID_SIZE[BASE])
            n = grid.shape[0]
            tot = np.zeros(2 * n - 1)
            for a in range(n):
                tot[a : a + n] += grid[a]
            k = np.arange(len(tot))
            var += float((tot * k * k).sum() - (tot * k).sum() ** 2)
            over[i] = [tot[int(line) + 1 :].sum() for line in TOTAL_LINES]
        print(f"\nσ {sigma:+.2f} | variância prevista média {var / len(ids):.3f} (+ variância das médias)")
        for k, line in enumerate(TOTAL_LINES):
            print(f"  mais de {line}: prevista {over[:, k].mean():.3f} × real {(total > line).mean():.3f}")
    print("\nPor time (binomial negativa do lado):")
    for side, lam, alpha, y in (("mandante", lh, ah, yh), ("visitante", la, aa, ya)):
        for line in SIDE_LINES:
            from intellisports.forecasting import counts

            p = np.array([counts.negbin_over(m, alpha, line) for m in lam])
            print(f"  {side} mais de {line}: prevista {p.mean():.3f} × real {(y > line).mean():.3f}")


if __name__ == "__main__":
    main()
