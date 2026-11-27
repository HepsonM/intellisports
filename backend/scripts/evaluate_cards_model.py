"""Avalia o modelo de cartões no histórico, em walk-forward por ano (treina com tudo antes, testa o ano seguinte).

Pergunta: cada fator (times, faltas, árbitro, confronto direto) melhora a previsão do total de cartões em relação à
média da liga? Sem odds: é a qualidade da previsão, não o valor da aposta (esse vem depois, com pré-registro).

Uso: python scripts/evaluate_cards_model.py
"""

from datetime import date

import numpy as np
from sklearn.linear_model import PoissonRegressor
from sklearn.metrics import mean_poisson_deviance
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from intellisports.config import get_settings
from intellisports.forecasting import cards
from intellisports.models import Match

MODELS = {
    "M0 média da liga": ("league",),
    "M1 + times": ("league", "home_for", "away_for", "home_against", "away_against"),
    "M2 + faltas": (
        "league", "home_for", "away_for", "home_against", "away_against",
        "home_fouls", "away_fouls", "home_fouls_drawn", "away_fouls_drawn",
    ),
    "M3 + árbitro": (
        "league", "home_for", "away_for", "home_against", "away_against",
        "home_fouls", "away_fouls", "home_fouls_drawn", "away_fouls_drawn", "referee",
    ),
    "M4 + confronto direto": cards.FEATURES,
}  # fmt: skip
TEST_YEARS = range(2019, 2027)
LINES = (3.5, 4.5, 5.5)


def load() -> list[cards.CardGame]:
    factory = sessionmaker(create_engine(get_settings().database_url.get_secret_value()))
    with factory() as db:
        out = []
        for m in db.scalars(select(Match).where(Match.status == "finished", Match.home_yellow.is_not(None))):
            if None in (m.away_yellow, m.home_red, m.away_red):
                continue
            out.append(
                cards.CardGame(
                    m.id,
                    m.league,
                    m.kickoff_utc.date(),
                    m.home_team_id,
                    m.away_team_id,
                    cards.card_points(m.home_yellow, m.home_red),
                    cards.card_points(m.away_yellow, m.away_red),
                    m.home_fouls,
                    m.away_fouls,
                    m.referee,
                )  # fmt: skip
            )
        return out


def dispersion(y: np.ndarray, mu: np.ndarray) -> float:
    """α da binomial negativa pelo método dos momentos (variância = μ + α μ²)."""
    return max(0.0, float(np.mean((y - mu) ** 2 - mu) / np.mean(mu**2)))


def main() -> None:
    games = load()
    rows = cards.build_rows(games)
    print(f"jogos com cartões: {len(games)} | com fatores: {len(rows)}")
    years = np.array([r.game.day.year for r in rows])
    y = np.array([r.game.total for r in rows], dtype=float)
    preds: dict[str, np.ndarray] = {name: np.full(len(rows), np.nan) for name in MODELS}
    alphas: dict[str, float] = {}
    for year in TEST_YEARS:
        train, test = years < year, years == year
        if not test.any():
            continue
        for name, feats in MODELS.items():
            feats_x = np.array(cards.matrix(rows, feats))
            if feats == ("league",):
                mu = np.array([r.league_mean for r in rows])[test]
                mu_train = np.array([r.league_mean for r in rows])[train]
            else:
                model = PoissonRegressor(alpha=1e-4, max_iter=500).fit(feats_x[train], y[train])
                mu, mu_train = model.predict(feats_x[test]), model.predict(feats_x[train])
            preds[name][test] = mu
            alphas[name] = dispersion(y[train], mu_train)
    tested = ~np.isnan(preds["M0 média da liga"])
    print(f"jogos testados (2019–2026, fora da amostra): {int(tested.sum())}\n")
    print(
        f"{'modelo':24} {'desvio Poisson':>15} {'erro médio':>11} "
        + " ".join(f"{'Brier +' + str(line):>11}" for line in LINES)
    )
    for name in MODELS:
        mu, yt = preds[name][tested], y[tested]
        brier = []
        for line in LINES:
            p = np.array([cards.negbin_over(m, alphas[name], line) for m in mu])
            brier.append(float(np.mean((p - (yt > line)) ** 2)))
        print(f"{name:24} {mean_poisson_deviance(yt, mu):15.4f} {np.mean(np.abs(yt - mu)):11.3f} "
              + " ".join(f"{b:11.4f}" for b in brier))  # fmt: skip

    full, base = preds["M4 + confronto direto"], preds["M0 média da liga"]
    print("\nganho do modelo completo sobre a média da liga, por grupo (desvio Poisson; menor é melhor):")
    groups = {
        "Brasileirão": np.array([r.game.league == "BRASILEIRAO" for r in rows]),
        "Europa": np.array([r.game.league != "BRASILEIRAO" for r in rows]),
        "árbitro com 10+ jogos": np.array([r.referee_games >= 10 for r in rows]),
        "árbitro desconhecido": np.array([r.referee_games == 0 for r in rows]),
    }
    for label, mask in groups.items():
        m = mask & tested
        if m.sum() < 100:
            continue
        d0, d4 = mean_poisson_deviance(y[m], base[m]), mean_poisson_deviance(y[m], full[m])
        print(
            f"  {label:24} n={int(m.sum()):6d}  média da liga {d0:.4f}  completo {d4:.4f}  "
            f"ganho {100 * (1 - d4 / d0):.1f}%"
        )

    print("\ncalibração do modelo completo, P(mais de 4,5 cartões), em faixas:")
    p = np.array([cards.negbin_over(m, alphas["M4 + confronto direto"], 4.5) for m in full[tested]])
    hit = (y[tested] > 4.5).astype(float)
    edges = np.quantile(p, np.linspace(0, 1, 11))
    for lo, hi in zip(edges[:-1], edges[1:], strict=True):
        b = (p >= lo) & (p <= hi)
        print(
            f"  previsto {lo:.2f}–{hi:.2f}: média prevista {p[b].mean():.3f} | aconteceu {hit[b].mean():.3f} "
            f"| n={int(b.sum())}"
        )

    feats_x = np.array(cards.matrix(rows, cards.FEATURES))
    final = PoissonRegressor(alpha=1e-4, max_iter=500).fit(feats_x, y)
    print("\npesos do modelo completo (treinado em tudo; 1,0 = o fator conta inteiro):")
    for f, c in zip(cards.FEATURES, final.coef_, strict=True):
        print(f"  {f:18} {c:+.3f}")
    print(f"α da binomial negativa (variação além da Poisson): {alphas['M4 + confronto direto']:.3f}")
    print("data:", date.today().isoformat())


if __name__ == "__main__":
    main()
