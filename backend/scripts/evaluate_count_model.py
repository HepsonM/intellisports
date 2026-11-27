"""Avalia um modelo de contagem (cartões, escanteios) no histórico, em walk-forward por ano.

Treina com tudo antes do ano e testa o ano seguinte. Pergunta: cada fator (times, estilo, árbitro, confronto direto)
melhora a previsão do total em relação à média da liga? Sem odds: é a qualidade da previsão, não o valor da aposta
(esse vem depois, com pré-registro).

Uso: python scripts/evaluate_count_model.py --market cards
     python scripts/evaluate_count_model.py --market corners
"""

import argparse
from datetime import date

import numpy as np
from sklearn.linear_model import PoissonRegressor
from sklearn.metrics import mean_poisson_deviance
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from intellisports.config import get_settings
from intellisports.forecasting import counts
from intellisports.services import lines

TEST_YEARS = range(2019, 2027)


def load(market: lines.Market) -> list[counts.CountGame]:
    factory = sessionmaker(create_engine(get_settings().database_url.get_secret_value()))
    with factory() as db:
        return lines.load_games(db, market)


def variants(market: lines.Market) -> dict[str, tuple[str, ...]]:
    teams = ("league", "home_for", "away_for", "home_against", "away_against")
    style = (f"home_{market.aux}", f"away_{market.aux}", f"home_{market.aux}_drawn", f"away_{market.aux}_drawn")
    out = {"M0 média da liga": ("league",), "M1 + times": teams, f"M2 + estilo ({market.aux})": teams + style}
    if market.referee:
        out["M3 + árbitro"] = (*teams, *style, "referee")
    out["M4 + confronto direto"] = market.features
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--market", default="cards", choices=sorted(lines.MARKETS))
    market = lines.MARKETS[parser.parse_args().market]
    models = variants(market)
    games = load(market)
    rows = counts.build_rows(games, market.aux, market.referee)
    mean_total = float(np.mean([g.total for g in games]))
    probe = (round(mean_total) - 1.5, round(mean_total) - 0.5, round(mean_total) + 0.5)
    print(f"mercado: {market.unit} | jogos: {len(games)} | com fatores: {len(rows)} | média: {mean_total:.2f}")
    years = np.array([r.game.day.year for r in rows])
    y = np.array([r.game.total for r in rows], dtype=float)
    preds: dict[str, np.ndarray] = {name: np.full(len(rows), np.nan) for name in models}
    alphas: dict[str, float] = {}
    for year in TEST_YEARS:
        train, test = years < year, years == year
        if not test.any():
            continue
        for name, feats in models.items():
            feats_x = np.array(counts.matrix(rows, feats))
            if feats == ("league",):
                mu = np.array([r.league_mean for r in rows])[test]
                mu_train = np.array([r.league_mean for r in rows])[train]
            else:
                model = PoissonRegressor(alpha=1e-4, max_iter=500).fit(feats_x[train], y[train])
                mu, mu_train = model.predict(feats_x[test]), model.predict(feats_x[train])
            preds[name][test] = mu
            alphas[name] = lines.dispersion(y[train], mu_train)
    first, full_name = "M0 média da liga", "M4 + confronto direto"
    tested = ~np.isnan(preds[first])
    print(f"jogos testados (2019–2026, fora da amostra): {int(tested.sum())}\n")
    print(f"{'modelo':26} {'desvio':>8} {'erro médio':>11} " + " ".join(f"{'Brier +' + str(ln):>12}" for ln in probe))
    for name in models:
        mu, yt = preds[name][tested], y[tested]
        brier = [
            float(np.mean((np.array([counts.negbin_over(m, alphas[name], ln) for m in mu]) - (yt > ln)) ** 2))
            for ln in probe
        ]
        print(f"{name:26} {mean_poisson_deviance(yt, mu):8.4f} {np.mean(np.abs(yt - mu)):11.3f} "
              + " ".join(f"{b:12.4f}" for b in brier))  # fmt: skip

    full, base = preds[full_name], preds[first]
    print("\nganho do modelo completo sobre a média da liga, por grupo (desvio; menor é melhor):")
    groups = {
        "Brasileirão": np.array([r.game.league == "BRASILEIRAO" for r in rows]),
        "Europa": np.array([r.game.league != "BRASILEIRAO" for r in rows]),
    }
    for label, mask in groups.items():
        m = mask & tested
        if m.sum() < 100:
            continue
        d0, d4 = mean_poisson_deviance(y[m], base[m]), mean_poisson_deviance(y[m], full[m])
        print(f"  {label:14} n={int(m.sum()):6d}  média da liga {d0:.4f}  completo {d4:.4f}  "
              f"ganho {100 * (1 - d4 / d0):.1f}%")  # fmt: skip

    line = probe[1]
    print(f"\ncalibração do modelo completo, P(mais de {line}), em faixas:")
    p = np.array([counts.negbin_over(m, alphas[full_name], line) for m in full[tested]])
    hit = (y[tested] > line).astype(float)
    edges = np.quantile(p, np.linspace(0, 1, 11))
    for lo, hi in zip(edges[:-1], edges[1:], strict=True):
        b = (p >= lo) & (p <= hi)
        print(f"  previsto {lo:.2f}–{hi:.2f}: média prevista {p[b].mean():.3f} | aconteceu {hit[b].mean():.3f} "
              f"| n={int(b.sum())}")  # fmt: skip

    feats_x = np.array(counts.matrix(rows, market.features))
    final = PoissonRegressor(alpha=1e-4, max_iter=500).fit(feats_x, y)
    print("\npesos do modelo completo (treinado em tudo; 1,0 = o fator conta inteiro):")
    for f, c in zip(market.features, final.coef_, strict=True):
        print(f"  {f:20} {c:+.3f}")
    print(f"α da binomial negativa (variação além da Poisson): {alphas[full_name]:.3f}")
    print("data:", date.today().isoformat())


if __name__ == "__main__":
    main()
