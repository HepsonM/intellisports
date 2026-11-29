"""Ajusta o modelo ao vivo v2 (forecasting/live_goals.py) no histórico de eventos e compara com o v1 fora da amostra.

Uso (dentro do container):
    python scripts/fit_live_goals.py            # ajusta, avalia e grava forecasting/live_goals_params.json
    python scripts/fit_live_goals.py --dry-run  # só mostra

Ajuste: temporadas até 2022/23 (Brasil até 2022). Avaliação: 2023/24 em diante (Brasil 2023 em diante), nos minutos
15, 30, intervalo, 60, 75 e 85, com o placar e as expulsões daquele momento: resultado final, mais de 2,5 e próximo
gol. A força dos times vem do fechamento sem margem (Pinnacle; sem ela, a média), o mesmo para o v1 e o v2.
"""

import argparse
import math
from collections import defaultdict
from datetime import UTC, datetime

import numpy as np
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from intellisports.config import get_settings
from intellisports.evaluation import dataset
from intellisports.forecasting import live_goals as lg
from intellisports.models import Match, MatchEventHistory
from intellisports.services import live_model, odds_math

CHECKPOINTS = [("1H", 15), ("1H", 30), ("HT", 45), ("2H", 60), ("2H", 75), ("2H", 85)]


def is_fit_season(season: str) -> bool:
    return (int(season[:4]) <= 2022) if "/" in season else int(season) <= 2022


def lambdas(match: dataset.EvalMatch, cache: dict[int, tuple[float, float]]) -> tuple[float, float] | None:
    if match.info.id in cache:
        return cache[match.info.id]
    for book in ("pinnacle", "market_avg"):
        prices = match.closing.get((book, "1x2", 0.0))
        if not prices or set(prices) != {"home", "draw", "away"}:
            continue
        fair = odds_math.fair_probabilities([prices["home"], prices["draw"], prices["away"]])
        totals = match.closing.get((book, "ou", 2.5))
        over = odds_math.fair_probabilities([totals["over"], totals["under"]])[0] if totals else None
        cache[match.info.id] = live_model.prematch_lambdas(fair[0], fair[1], fair[2], over)
        return cache[match.info.id]
    return None


def load(db, leagues: list[str]) -> list[tuple[dataset.EvalMatch, lg.GameEvents]]:
    out = []
    cache: dict[int, tuple[float, float]] = {}
    for league in leagues:
        done = select(Match.season).where(Match.league == league, Match.history_events_at.is_not(None))
        seasons = sorted(set(db.scalars(done)))
        for season in seasons:
            matches = dataset.load(db, [league], [season], ["pinnacle", "market_avg"], ["1x2", "ou"])
            ids = [m.info.id for m in matches]
            events: dict[int, list[MatchEventHistory]] = defaultdict(list)
            for e in db.scalars(
                select(MatchEventHistory).where(
                    MatchEventHistory.match_id.in_(ids), MatchEventHistory.type.in_(("Goal", "Card"))
                )
            ):
                events[e.match_id].append(e)
            done = set(db.scalars(select(Match.id).where(Match.id.in_(ids), Match.history_events_at.is_not(None))))
            kept = 0
            for m in matches:
                if m.info.id not in done:
                    continue
                evs = events.get(m.info.id, [])
                goals = [(lg.step_of(e.minute, e.extra), e.side) for e in evs
                         if e.type == "Goal" and e.detail in lg.GOAL_DETAILS]  # fmt: skip
                home = sum(1 for _, s in goals if s == "home")
                if (home, len(goals) - home) != (m.result.home_goals, m.result.away_goals):
                    continue  # eventos que não batem com o placar (gol anulado sem registro, falha da fonte)
                lam = lambdas(m, cache)
                if lam is None:
                    continue
                reds = [(lg.step_of(e.minute, e.extra), e.side) for e in evs if e.type == "Card" and "Red" in e.detail]
                out.append((m, lg.GameEvents(lam[0], lam[1], sorted(goals), sorted(reds))))
                kept += 1
            print(f"{league} {season}: {kept} de {len(matches)} jogos usados", flush=True)
    return out


def log_loss(probs: list[float], outcome: int) -> float:
    return -math.log(max(probs[outcome], 1e-12))


def evaluate(params: lg.Params, games: list[tuple[dataset.EvalMatch, lg.GameEvents]]) -> dict[str, dict[str, float]]:
    sums: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0])  # v1, v2, n
    for m, g in games:
        final = (
            0 if m.result.home_goals > m.result.away_goals else 1 if m.result.home_goals == m.result.away_goals else 2
        )
        over = int(m.result.home_goals + m.result.away_goals > 2.5)
        for status, minute in CHECKPOINTS:
            start = lg.start_step(status, minute, None)
            hg = sum(1 for s, side in g.goals if s < start and side == "home")
            ag = sum(1 for s, side in g.goals if s < start and side == "away")
            rh = sum(1 for s, side in g.reds if s < start and side == "home")
            ra = sum(1 for s, side in g.reds if s < start and side == "away")
            later = [side for s, side in g.goals if s >= start]
            nxt = 0 if later and later[0] == "home" else 1 if later else 2
            v1 = live_model.probabilities(g.lambda_home, g.lambda_away, minute, hg, ag, rh, ra)
            v2 = lg.outlook(params, g.lambda_home, g.lambda_away, start, hg, ag, rh, ra)
            label = f"{status} {minute}'"
            for market, a, b, outcome in (
                ("resultado", [v1.home, v1.draw, v1.away], [v2.home, v2.draw, v2.away], final),
                ("mais de 2,5", [1 - v1.over_2_5, v1.over_2_5], [1 - v2.over_2_5, v2.over_2_5], over),
                ("próximo gol", [v1.next_goal_home, v1.next_goal_away, v1.no_more_goals],
                 [v2.next_goal_home, v2.next_goal_away, v2.no_more_goals], nxt),
            ):  # fmt: skip
                for key in (f"{market} · {label}", market):
                    sums[key][0] += log_loss(a, outcome)
                    sums[key][1] += log_loss(b, outcome)
                    sums[key][2] += 1
    return {
        k: {"v1": v[0] / v[2], "v2": v[1] / v[2], "gain": 1 - (v[1] / v[0]), "n": v[2]} for k, v in sorted(sums.items())
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--leagues", nargs="*")
    args = parser.parse_args()
    factory = sessionmaker(create_engine(get_settings().database_url.get_secret_value()))
    with factory() as db:
        leagues = args.leagues or sorted(
            set(db.scalars(select(Match.league).where(Match.history_events_at.is_not(None))))
        )
        games = load(db, leagues)
    train = [x for x in games if is_fit_season(x[0].info.season)]
    test = [x for x in games if not is_fit_season(x[0].info.season)]
    print(f"ajuste: {len(train)} jogos · avaliação: {len(test)} jogos", flush=True)
    params, info = lg.fit(g for _, g in train)
    print("faixas (taxa relativa ao ritmo médio):")
    for name, b in zip(lg.BUCKETS, params.bucket, strict=True):
        print(f"  {name}: {math.exp(b):.3f}")
    print("placar (multiplicador da taxa do time):")
    for period, row in zip(lg.PERIODS, params.state, strict=True):
        print("  " + period + ": " + ", ".join(f"{s} {math.exp(v):.2f}" for s, v in zip(lg.STATES, row, strict=True)))
    print(f"expulsão: própria {math.exp(params.red_own):.2f}, do adversário {math.exp(params.red_opp):.2f}")
    report = evaluate(params, test)
    print("log loss fora da amostra (menor é melhor):")
    for key, r in report.items():
        print(f"  {key}: v1 {r['v1']:.4f} · v2 {r['v2']:.4f} · ganho {r['gain']:+.2%} · n {int(r['n'])}")
    if not args.dry_run:
        lg.PARAMS_FILE.write_text(
            params.to_json(
                {
                    "fitted_at": datetime.now(UTC).isoformat(),
                    "train_games": len(train),
                    "test_games": len(test),
                    "goals": info["goals"],
                    "leagues": leagues,
                    "evaluation": {k: v for k, v in report.items() if "·" not in k},
                }
            ),
            encoding="utf-8",
        )
        print("gravado em", lg.PARAMS_FILE)


if __name__ == "__main__":
    np.seterr(all="ignore")
    main()
