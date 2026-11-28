"""Avalia o handicap asiático e o 1x2 de escanteios montados dos dois modelos por time (walk-forward por ano).

Nos dados, os resíduos do mandante e do visitante têm correlação negativa (quando um time domina, o outro tem menos
escanteios); por isso a matriz usa o fator de domínio σ de `grid_markets.matrix`, escolhido em 2019–2021 e avaliado
em 2022–2026, fora da escolha, contra a referência sem os times (só a média de mando da liga).

Uso: python scripts/evaluate_corners_handicap.py [corners|cards|cards-noref|goals]
"""

import math
import sys

import numpy as np
from sklearn.linear_model import PoissonRegressor
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from intellisports.config import get_settings
from intellisports.evaluation.settlement import outcome_grids
from intellisports.forecasting import grid_markets, team_counts
from intellisports.services import lines

TEST_YEARS = range(2019, 2027)
CHOOSE_YEARS = range(2019, 2022)  # escolha do σ; o resto é avaliação
SIGMAS = (
    -0.6,
    -0.5,
    -0.4,
    -0.3,
    -0.2,
    -0.1,
    0.0,
    0.1,
    0.15,
    0.2,
    0.25,
    0.3,
    0.35,
)  # negativo: as duas contagens sobem juntas
ARG = sys.argv[1] if len(sys.argv) > 1 else "corners"
BASE = ARG.split("-")[0]  # "cards-noref": cartões sem o árbitro (comparação)
REFEREE = BASE == "cards" and not ARG.endswith("-noref")
NAMES = team_counts.features(REFEREE)
LINES = {
    "corners": (-3.5, -2.5, -1.5, -0.5, 0.5, 1.5, 2.5),
    "cards": (-1.5, -0.5, 0.0, 0.5, 1.5),
    "goals": (-1.5, -1.0, -0.5, -0.25, 0.0, 0.25, 0.5, 1.5),
}[BASE]


def predictions(rows: list[team_counts.SideRow], side: str) -> dict[int, tuple[float, float, int, int]]:
    """match_id → (λ fora da amostra, λ da média de mando, escanteios reais, ano) de um lado."""
    rs = [r for r in rows if r.side == side]
    years = np.array([r.game.day.year for r in rs])
    y = np.array([r.target for r in rs], dtype=float)
    x = np.array(team_counts.matrix(rs, NAMES))
    pred = np.full(len(rs), np.nan)
    for year in TEST_YEARS:
        train, test = years < year, years == year
        if test.any():
            pred[test] = PoissonRegressor(alpha=1e-4, max_iter=800).fit(x[train], y[train]).predict(x[test])
    return {
        r.game.match_id: (float(p), math.exp(r.x["league"]), int(r.target), r.game.day.year)
        for r, p in zip(rs, pred, strict=True)
        if not np.isnan(p)
    }


def scores(lh, ah, la, aa, sigma, y_h, y_a):  # type: ignore[no-untyped-def]
    """(log loss do 1x2, log loss médio das linhas do handicap, P por linha, P(1x2), resultado)."""
    outcome = np.where(y_h > y_a, 0, np.where(y_h == y_a, 1, 2))
    p3 = np.zeros((len(lh), 3))
    pah = np.zeros((len(lh), len(LINES)))
    for i in range(len(lh)):
        grid = grid_markets.matrix(lh[i], ah, la[i], aa, sigma)
        p3[i] = grid_markets.three_way(grid)
        pah[i] = [grid_markets.ah_effective(grid, line, "home") for line in LINES]
    ll3 = float(-np.mean(np.log(np.clip(p3[np.arange(len(outcome)), outcome], 1e-9, 1))))
    ll_ah = []
    for k, line in enumerate(LINES):
        w, lo = realized(line, y_h, y_a)
        ok = w + lo > 0
        ll_ah.append(float(-np.sum(w[ok] * np.log(pah[ok, k]) + lo[ok] * np.log(1 - pah[ok, k])) / np.sum(w + lo)))
    return ll3, float(np.mean(ll_ah)), pah, p3, outcome


def realized(line: float, y_h: np.ndarray, y_a: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Fração ganha e perdida do mandante com a linha, jogo a jogo (devolução e meia aposta contam certo)."""
    won, lost = outcome_grids("ah", line, "home", int(max(y_h.max(), y_a.max())) + 1)
    return won[y_h, y_a], lost[y_h, y_a]


def main() -> None:
    factory = sessionmaker(create_engine(get_settings().database_url.get_secret_value()))
    with factory() as db:
        games = lines.load_games(db, lines.TEAM_BASES[BASE])
        feats = lines.history_market_features(db)
    rows = team_counts.build_rows(games, feats, REFEREE)
    home, away = predictions(rows, "home"), predictions(rows, "away")
    ids = sorted(set(home) & set(away))
    lam_h = np.array([home[i][0] for i in ids])
    lam_a = np.array([away[i][0] for i in ids])
    base_h = np.array([home[i][1] for i in ids])
    base_a = np.array([away[i][1] for i in ids])
    y_h = np.array([home[i][2] for i in ids], dtype=int)
    y_a = np.array([away[i][2] for i in ids], dtype=int)
    year = np.array([home[i][3] for i in ids])
    alpha_h, alpha_a = lines.dispersion(y_h, lam_h), lines.dispersion(y_a, lam_a)
    resid = np.corrcoef((y_h - lam_h) / np.sqrt(lam_h), (y_a - lam_a) / np.sqrt(lam_a))[0, 1]
    print(f"jogos: {len(ids)} | α mandante {alpha_h:.3f}, visitante {alpha_a:.3f}")
    print(f"correlação dos resíduos mandante × visitante: {resid:+.3f} (0 = independentes)")

    choose = np.isin(year, list(CHOOSE_YEARS))
    print(f"\nEscolha do σ em {CHOOSE_YEARS.start}–{CHOOSE_YEARS.stop - 1} ({int(choose.sum())} jogos):")
    best, best_ll = 0.0, math.inf
    for sigma in SIGMAS:
        ll3, ll_ah, *_ = scores(lam_h[choose], alpha_h, lam_a[choose], alpha_a, sigma, y_h[choose], y_a[choose])
        print(f"  σ {sigma:.2f}: log loss 1x2 {ll3:.4f} | handicap (média das linhas) {ll_ah:.4f}")
        if ll3 + ll_ah < best_ll:
            best, best_ll = sigma, ll3 + ll_ah
    print(f"  escolhido: σ = {best:.2f}")

    test = ~choose
    print(f"\nAvaliação em {CHOOSE_YEARS.stop}–{TEST_YEARS.stop - 1} ({int(test.sum())} jogos), fora da escolha:")
    for label, sigma in (("independentes", 0.0), (f"σ {best:.2f}", best)):
        ll3, ll_ah, pah, p3, outcome = scores(lam_h[test], alpha_h, lam_a[test], alpha_a, sigma, y_h[test], y_a[test])
        print(f"  {label}: log loss 1x2 {ll3:.4f} | handicap {ll_ah:.4f}")
    ll3b, ll_ahb, *_ = scores(base_h[test], alpha_h, base_a[test], alpha_a, best, y_h[test], y_a[test])
    print(f"  só a média de mando (σ {best:.2f}): log loss 1x2 {ll3b:.4f} | handicap {ll_ahb:.4f}")
    print(f"  ganho do modelo: 1x2 {100 * (1 - ll3 / ll3b):.1f}% | handicap {100 * (1 - ll_ah / ll_ahb):.1f}%")
    real3 = np.round(np.bincount(outcome, minlength=3) / len(outcome), 3)
    print(f"  1x2 real {real3} × previsto {p3.mean(axis=0).round(3)}")
    print("  calibração de P(mandante mais), por faixa:")
    for lo in np.arange(0.2, 0.9, 0.1):
        sel = (p3[:, 0] >= lo) & (p3[:, 0] < lo + 0.1)
        if sel.sum() >= 200:
            real = (outcome[sel] == 0).mean()
            print(
                f"    {lo:.1f}–{lo + 0.1:.1f}: prevista {p3[sel, 0].mean():.3f} × real {real:.3f} (n={int(sel.sum())})"
            )
    print("  handicap, chance prevista × real de o mandante cobrir:")
    for k, line in enumerate(LINES):
        w, lo = realized(line, y_h[test], y_a[test])
        print(f"    {line:+.2f}: prevista {pah[:, k].mean():.3f} × real {w.sum() / (w + lo).sum():.3f}")


if __name__ == "__main__":
    main()
