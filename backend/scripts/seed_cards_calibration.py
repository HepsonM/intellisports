"""Cartões por time: ganho do árbitro e correção histórica do handicap de cartões (ajustada em 2019–2021, conferida
em 2022–2026, fora da escolha).

O árbitro é um fator comum aos dois times: deve melhorar a previsão de cada lado, mas pouco a diferença. O handicap de
cartões superestima o mandante; a correção no logit (a mesma de `services/calibration.py`) é ajustada nas previsões
walk-forward de 2019–2021 e, se melhorar 2022–2026, pode ser gravada como ponto de partida com `--save`.

Uso: python scripts/seed_cards_calibration.py [--save]
"""

import sys
from datetime import UTC, datetime
from types import SimpleNamespace

import numpy as np
from sklearn.linear_model import PoissonRegressor
from sklearn.metrics import mean_poisson_deviance
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from intellisports.config import get_settings
from intellisports.evaluation.settlement import outcome_grids
from intellisports.forecasting import grid_markets, team_counts
from intellisports.models import CalibrationShift
from intellisports.services import calibration, lines

TEST_YEARS = range(2019, 2027)
LINES = (-1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5)


def walk_forward(
    rows: list[team_counts.SideRow], side: str, names: tuple[str, ...]
) -> dict[int, tuple[float, int, int]]:
    rs = [r for r in rows if r.side == side]
    years = np.array([r.game.day.year for r in rs])
    y = np.array([r.target for r in rs], dtype=float)
    x = np.array(team_counts.matrix(rs, names))
    pred = np.full(len(rs), np.nan)
    for year in TEST_YEARS:
        train, test = years < year, years == year
        if test.any():
            pred[test] = PoissonRegressor(alpha=1e-4, max_iter=800).fit(x[train], y[train]).predict(x[test])
    return {
        r.game.match_id: (float(p), int(r.target), r.game.day.year)
        for r, p in zip(rs, pred, strict=True)
        if not np.isnan(p)
    }


def main() -> None:
    factory = sessionmaker(create_engine(get_settings().database_url.get_secret_value()))
    with factory() as db:
        games = lines.load_games(db, lines.TEAM_BASES["cards"])
        feats = lines.history_market_features(db)
    rows = team_counts.build_rows(games, feats, referee=True)
    preds = {}
    for referee in (False, True):
        names = team_counts.features(referee)
        preds[referee] = {side: walk_forward(rows, side, names) for side in team_counts.SIDES}
        print(f"\nárbitro {'sim' if referee else 'não'}:")
        for side in team_counts.SIDES:
            got = preds[referee][side]
            y = np.array([v[1] for v in got.values()], dtype=float)
            mu = np.array([v[0] for v in got.values()])
            print(f"  {side}: desvio de Poisson {mean_poisson_deviance(y, mu):.4f} (n={len(y)})")

    home, away = preds[True]["home"], preds[True]["away"]
    ids = sorted(set(home) & set(away))
    lh = np.array([home[i][0] for i in ids])
    la = np.array([away[i][0] for i in ids])
    yh = np.array([home[i][1] for i in ids])
    ya = np.array([away[i][1] for i in ids])
    year = np.array([home[i][2] for i in ids])
    ah, aa = lines.dispersion(yh, lh), lines.dispersion(ya, la)
    records = []  # (ano, linha, chance efetiva do mandante, ganha, perdida)
    for i in range(len(ids)):
        grid = grid_markets.matrix(lh[i], ah, la[i], aa, 0.0, 16)
        for line in LINES:
            won, lost = outcome_grids("ah", line, "home", 16)
            w, lo = float(won[min(yh[i], 15), min(ya[i], 15)]), float(lost[min(yh[i], 15), min(ya[i], 15)])
            if w + lo > 0:
                records.append((year[i], line, grid_markets.ah_effective(grid, line, "home"), w, lo))
    choose = [SimpleNamespace(model=p, won=w, lost=lo) for y, _, p, w, lo in records if y < 2022]
    shift = calibration.fit_shift(choose)  # type: ignore[arg-type]
    print(f"\ncorreção do handicap de cartões ajustada em 2019–2021 ({len(choose)} linhas): {shift:+.3f}")
    test = [(line, p, w, lo) for y, line, p, w, lo in records if y >= 2022]
    for label, c in (("sem correção", 0.0), ("com correção", shift)):
        fixed = np.array([1 / (1 + np.exp(-(np.log(p / (1 - p)) + c))) for _, p, _, _ in test])
        w = np.array([t[2] for t in test])
        lo = np.array([t[3] for t in test])
        ll = -np.sum(w * np.log(fixed) + lo * np.log(1 - fixed)) / np.sum(w + lo)
        real = w.sum() / (w + lo).sum()
        print(f"  2022–2026 {label}: log loss {ll:.4f} | média prevista {fixed.mean():.3f} × real {real:.3f}")
        for line in LINES:
            sel = np.array([t[0] == line for t in test])
            print(f"    {line:+.1f}: {fixed[sel].mean():.3f} × {w[sel].sum() / (w[sel] + lo[sel]).sum():.3f}")
    if "--save" in sys.argv:
        with factory() as db:
            db.add(
                CalibrationShift(
                    market="cards_ah",
                    fitted_at=datetime.now(UTC),
                    samples=len(choose),
                    shift=shift,
                    model_mean=0.0,
                    real_mean=0.0,
                    market_mean=0.0,
                    brier_model=0.0,
                    brier_fixed=0.0,
                    brier_market=0.0,
                )  # fmt: skip
            )
            db.commit()
        print("gravada como ponto de partida (histórico 2019–2021)")


if __name__ == "__main__":
    main()
