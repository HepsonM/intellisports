"""Revisão do modelo de escanteios (27/11/2026): fatores novos testados em walk-forward, só com dados anteriores.

Base: o molde de contagem (times, chutes feitos e sofridos, confronto direto), ~1% melhor que a média da liga.
Ideias testadas (construção do modelo, avaliada pela qualidade da previsão; o teste de valor de uma versão nova
precisa de pré-registro próprio):
- mando: escanteios a favor e contra do mandante nos jogos em casa e do visitante nos jogos fora (últimos 10);
- força relativa pelo mercado: log(chance do mandante ÷ chance do visitante), sem margem, odd de pré-fechamento da
  média das casas (sexta ou terça; nunca a de fechamento quando há a de pré-fechamento) e o seu valor absoluto;
- jogo aberto pelo mercado: chance de mais de 2,5 gols (sem margem), em log-odds.

Uso: python scripts/explore_corners_model.py
"""

import math
from collections import defaultdict, deque
from datetime import date

import numpy as np
from sklearn.linear_model import PoissonRegressor
from sklearn.metrics import mean_poisson_deviance
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from intellisports.config import get_settings
from intellisports.forecasting import counts
from intellisports.models import Match, OddsQuote
from intellisports.services import lines

TEST_YEARS = range(2019, 2027)
VENUE_GAMES = 10
VENUE_PRIOR = 4.0


def market_features(db) -> dict[int, dict[str, float]]:
    """Por jogo: força relativa e jogo aberto, sem margem; pré-fechamento da média das casas, senão fechamento."""
    quotes: dict[tuple[int, str], dict[str, dict[str, float]]] = defaultdict(lambda: defaultdict(dict))
    query = select(OddsQuote.match_id, OddsQuote.market, OddsQuote.line, OddsQuote.selection, OddsQuote.phase,
                   OddsQuote.price).where(OddsQuote.bookmaker == "market_avg")  # fmt: skip
    for match_id, market, line, selection, phase, price in db.execute(query):
        if market == "1x2" or (market == "ou" and abs(line - 2.5) < 1e-9):
            quotes[(match_id, phase)][market][selection] = price
    out: dict[int, dict[str, float]] = {}
    for (match_id, phase), markets in quotes.items():
        if phase != "pre_closing" and (match_id, "pre_closing") in quotes:
            continue
        feats: dict[str, float] = {}
        x = markets.get("1x2", {})
        if {"home", "draw", "away"} <= set(x):
            inv = {k: 1 / v for k, v in x.items()}
            total = sum(inv.values())
            ph, pa = inv["home"] / total, inv["away"] / total
            feats["sup"] = math.log(ph / pa)
            feats["abs_sup"] = abs(feats["sup"])
        o = markets.get("ou", {})
        if {"over", "under"} <= set(o):
            po = (1 / o["over"]) / (1 / o["over"] + 1 / o["under"])
            feats["open"] = math.log(po / (1 - po))
        if feats:
            out[match_id] = feats
    return out


def venue_features(games: list[counts.CountGame], league_of: dict[int, str]) -> dict[int, dict[str, float]]:
    """Escanteios do mandante em casa e do visitante fora (últimos 10), encolhidos para a média de mando da liga."""
    games = sorted(games, key=lambda g: (g.day, g.match_id))
    home_hist: dict[int, deque[tuple[int, int]]] = defaultdict(lambda: deque(maxlen=VENUE_GAMES))
    away_hist: dict[int, deque[tuple[int, int]]] = defaultdict(lambda: deque(maxlen=VENUE_GAMES))
    league_home: dict[str, deque[tuple[int, int]]] = defaultdict(lambda: deque(maxlen=380))
    out: dict[int, dict[str, float]] = {}
    i = 0
    while i < len(games):
        day = games[i].day
        batch = []
        while i < len(games) and games[i].day == day:
            batch.append(games[i])
            i += 1
        for g in batch:
            lg = league_home[g.league]
            if len(lg) < 100:
                continue
            mh = sum(h for h, _ in lg) / len(lg)
            ma = sum(a for _, a in lg) / len(lg)

            def shrunk(values: list[int], prior: float) -> float:
                return (sum(values) + VENUE_PRIOR * prior) / (len(values) + VENUE_PRIOR)

            hh, aa = home_hist[g.home], away_hist[g.away]
            out[g.match_id] = {
                "lg_home": math.log(mh),
                "lg_away": math.log(ma),
                "venue_home_for": math.log(shrunk([h for h, _ in hh], mh) / mh),
                "venue_home_against": math.log(shrunk([a for _, a in hh], ma) / ma),
                "venue_away_for": math.log(shrunk([a for _, a in aa], ma) / ma),
                "venue_away_against": math.log(shrunk([h for h, _ in aa], mh) / mh),
            }
        for g in batch:
            if g.pending:
                continue
            home_hist[g.home].append((g.home_n, g.away_n))
            away_hist[g.away].append((g.home_n, g.away_n))
            league_home[g.league].append((g.home_n, g.away_n))
    return out


def main() -> None:
    market = lines.MARKETS["corners"]
    factory = sessionmaker(create_engine(get_settings().database_url.get_secret_value()))
    with factory() as db:
        games = lines.load_games(db, market)
        odds = market_features(db)
        league_of = {m.id: m.league for m in db.scalars(select(Match))}
    rows = counts.build_rows(games, market.aux, market.referee)
    venue = venue_features(games, league_of)
    base = list(market.features)
    variants = {
        "base (atual)": base,
        "+ mando": base + ["venue_home_for", "venue_home_against", "venue_away_for", "venue_away_against"],
        "+ mercado": base + ["sup", "abs_sup", "open"],
        "+ mando + mercado": base
        + ["venue_home_for", "venue_home_against", "venue_away_for", "venue_away_against", "sup", "abs_sup", "open"],
    }
    covered = sum(1 for r in rows if r.game.match_id in odds)
    print(f"jogos: {len(rows)} | com odds de pré-jogo: {covered} ({covered / len(rows):.0%})")

    def value(r: counts.Row, f: str) -> float:
        if f in r.x:
            return r.x[f]
        return venue.get(r.game.match_id, {}).get(f, odds.get(r.game.match_id, {}).get(f, 0.0))

    years = np.array([r.game.day.year for r in rows])
    y = np.array([r.game.total for r in rows], dtype=float)
    league_mean = np.array([r.league_mean for r in rows])
    preds = {"média da liga": np.full(len(rows), np.nan)}
    preds.update({k: np.full(len(rows), np.nan) for k in variants})
    weights: dict[str, np.ndarray] = {}
    for year in TEST_YEARS:
        train, test = years < year, years == year
        if not test.any():
            continue
        preds["média da liga"][test] = league_mean[test]
        for name, feats in variants.items():
            x = np.array([[value(r, f) for f in feats] for r in rows])
            model = PoissonRegressor(alpha=1e-4, max_iter=800).fit(x[train], y[train])
            preds[name][test] = model.predict(x[test])
            weights[name] = model.coef_
    tested = ~np.isnan(preds["média da liga"])
    d0 = mean_poisson_deviance(y[tested], preds["média da liga"][tested])
    print(f"jogos testados (2019–2026, fora da amostra): {int(tested.sum())}\n")
    for name, mu in preds.items():
        d = mean_poisson_deviance(y[tested], mu[tested])
        p = np.array([counts.negbin_over(m, 0.014, 9.5) for m in mu[tested]])
        brier = float(np.mean((p - (y[tested] > 9.5)) ** 2))
        print(
            f"{name:22} desvio {d:.4f} | ganho sobre a média da liga {100 * (1 - d / d0):4.1f}% "
            f"| Brier +9,5 {brier:.4f}"
        )
    full = variants["+ mando + mercado"]
    print("\npesos da versão completa (último treino):")
    for f, c in zip(full, weights["+ mando + mercado"], strict=True):
        print(f"  {f:20} {c:+.3f}")
    team_level(rows, value, years)
    print("data:", date.today().isoformat())


def team_level(rows, value, years) -> None:
    """Escanteios de cada time (mandante e visitante), com a força relativa do mercado."""
    print("\nescanteios de cada time (mandante e visitante):")
    sides = {
        "mandante": ("home", "away", "lg_home", 1.0),
        "visitante": ("away", "home", "lg_away", -1.0),
    }
    for label, (me, opp, lg, sign) in sides.items():
        y = np.array([r.game.home_n if me == "home" else r.game.away_n for r in rows], dtype=float)
        venue_for = f"venue_{me}_for"
        venue_opp = f"venue_{opp}_against"
        base = [lg, f"{me}_for", f"{opp}_against", f"{me}_shots", f"{opp}_shots_drawn", venue_for, venue_opp]
        variants = {"times e mando": base, "+ mercado": base + ["sup", "open"]}
        mean_pred = np.array([math.exp(value(r, lg)) if value(r, lg) else np.nan for r in rows])
        preds = {k: np.full(len(rows), np.nan) for k in variants}
        for year in TEST_YEARS:
            train, test = years < year, years == year
            if not test.any():
                continue
            for name, feats in variants.items():
                x = np.array([[value(r, f) * (sign if f == "sup" else 1.0) for f in feats] for r in rows])
                model = PoissonRegressor(alpha=1e-4, max_iter=800).fit(x[train], y[train])
                preds[name][test] = model.predict(x[test])
        tested = ~np.isnan(preds["times e mando"]) & ~np.isnan(mean_pred)
        d0 = mean_poisson_deviance(y[tested], mean_pred[tested])
        print(f"  {label}: média de mando da liga {d0:.4f}")
        for name, mu in preds.items():
            d = mean_poisson_deviance(y[tested], mu[tested])
            print(f"    {name:16} desvio {d:.4f} | ganho {100 * (1 - d / d0):4.1f}%")


if __name__ == "__main__":
    main()
