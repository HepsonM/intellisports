# ruff: noqa
# mypy: ignore-errors
# Exploração do especialista (27/12/2026, rodada 8): hack_r8_collect.py grava os minutos candidatos; depois
# `cat hack_r8_analyze.py hack_r8_index.py | python -` (o índice usa nomes do analyze).
"""Rodada 8 do analista (27/12/2026), passo 1: coleta dos minutos candidatos das regras 87 e 88.

Uma passada de replay. Para cada foto de cada jogo encerrado desde 25/11, em janelas largas (HT 15'-44', FT 65'-89'),
para cada lado, grava o minuto candidato (placar livre, pressão livre, sem odd mínima) com o preço da linha "mais um
gol" (alerts.market_at), o resultado (alerts.settle, em cache por jogo e linha) e os índices só com o que se sabia
até a foto. Também roda o replay oficial das regras 87 e 88 para conferir o emulador.

Saída: data/analysis/hack_r8_rows.pkl.gz (temporário).
"""

from __future__ import annotations

import gzip
import pickle
import sys
from datetime import UTC, datetime

sys.path.insert(0, "scripts")
from analyze_hack_rules import SINCE, variant  # noqa: E402
from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from intellisports.config import get_settings  # noqa: E402
from intellisports.models import AlertEvent, AlertRule, PrematchOdds, as_utc  # noqa: E402
from intellisports.services import (  # noqa: E402
    alerts,
    odds_math,  # noqa: E402
    pressure,
    replay,
)

OUT = "data/analysis/hack_r8_rows.pkl.gz"
WIDE = {87: (15, 44), 88: (65, 89)}


def st(snap, side, key):
    v = ((snap.stats or {}).get(side) or {}).get(key)
    return float(v) if isinstance(v, int | float) else 0.0


def win10(prefix, side, key, minutes=10):
    return alerts._window_sum(prefix, side, key, prefix[-1].minute, minutes)


def distinct_minutes(prefix, side, key, minutes=10):
    m = prefix[-1].minute
    out = set()
    for a, b in zip(prefix, prefix[1:], strict=False):
        if b.minute > m - minutes and st(b, side, key) > st(a, side, key):
            out.add(b.minute)
    return len(out)


def max_jump(prefix, side, key="xg", minutes=10):
    m = prefix[-1].minute
    best = 0.0
    for a, b in zip(prefix, prefix[1:], strict=False):
        if b.minute > m - minutes:
            best = max(best, st(b, side, key) - st(a, side, key))
    return best


def prematch(db, match):
    for source in ("api_football", "api_football_early"):
        row = db.get(PrematchOdds, (match.id, source))
        q = ((row.prices or {}).get("market_avg") or {}).get("1x2") if row is not None else None
        if q and q.get("home") and q.get("draw") and q.get("away"):
            f = odds_math.fair_probabilities([float(q["home"]), float(q["draw"]), float(q["away"])])
            return {"home": f[0], "draw": f[1], "away": f[2]}
    return None


def main() -> None:
    now = datetime.now(UTC)
    engine = create_engine(get_settings().database_url.get_secret_value())
    rows: list[dict] = []
    games: dict[int, dict] = {}
    official: dict[int, list] = {87: [], 88: []}
    with Session(engine) as db:
        rules = {
            r.id: alerts.RuleConfig.model_validate(r.config)
            for r in db.scalars(select(AlertRule).where(AlertRule.id.in_((87, 88))))
        }
        probe = {}
        for rid, (a, b) in WIDE.items():
            probe[rid] = {
                side: variant(
                    rules[rid],
                    {
                        "minute_from": a,
                        "minute_to": b,
                        "no_goal_from": None,
                        "no_goal_to": None,
                        "pressure_min": 0.0,
                        "pressure_minutes": 1,
                        "focus_score": None,
                        "red_card": "any",
                        "min_odd": None,
                        "pressure_side": side,
                    },
                )
                for side in ("home", "away")
            }
        cache: dict = {}
        settle = alerts.settle

        def outcome(match_id, market, line, at):
            key = (match_id, market, line)
            if key not in cache:
                ev = AlertEvent(
                    rule_id=0,
                    match_id=match_id,
                    at=at,
                    minute=0,
                    home_goals=0,
                    away_goals=0,
                    message="",
                    side="home",
                    market=market,
                    line=line,
                    odd=2.0,
                    fair=0.5,
                )
                cache[key] = settle(db, ev)
            return cache[key]

        def cached_settle(session, alert):
            p = outcome(alert.match_id, alert.market, alert.line, alert.at)
            if p is None:
                return None
            return alert.odd - 1.0 if p > 0 else (0.0 if p == 0 else -1.0)

        alerts.settle = cached_settle  # type: ignore[assignment]
        matches = replay.finished_matches(db, SINCE, now)
        for gi, match in enumerate(matches, 1):
            steps = replay.load_steps(db, match)
            if not steps:
                continue
            for rid in (87, 88):
                res = replay.ReplayResult()
                replay.replay_steps(db, rules[rid], match, steps, res)
                official[rid] += [
                    (e["match_id"], e["minute"], e["side"], e["odd"], e["fair"], e["profit"]) for e in res.entries
                ]
            fav = alerts.favorite_of(db, match)
            pm = prematch(db, match)
            games[match.id] = {
                "kickoff": as_utc(match.kickoff_utc),
                "league": match.league,
                "series": [(s.snap.minute, s.snap.status, s.snap.home_goals + s.snap.away_goals) for s in steps],
            }
            for si, step in enumerate(steps):
                snap = step.snap
                for rid in (87, 88):
                    a, b = WIDE[rid]
                    if not a <= snap.minute <= b:
                        continue
                    for side in ("home", "away"):
                        chk = alerts.check(probe[rid][side], step.prefix, step.points, step.seen, step.possession, fav)
                        if not chk.ok:
                            continue
                        target = rules[rid].target
                        line, odd, fair = alerts.market_at(step.market, target, side, snap)
                        if odd is None or fair is None:
                            continue
                        res_p = outcome(match.id, target, line, step.at)
                        if res_p is None or res_p == 0:
                            continue
                        other = "away" if side == "home" else "home"
                        mine, theirs = (
                            (snap.home_goals, snap.away_goals) if side == "home" else (snap.away_goals, snap.home_goals)
                        )
                        recent6 = [s for s in step.prefix if s.minute >= snap.minute - 6]
                        penalty6 = any(
                            e.side == side and "enalty" in (e.detail or "") and e.minute >= snap.minute - 6
                            for e in step.seen
                        )
                        jump6 = any(
                            st(y, side, "xg") - st(x, side, "xg") >= 0.30
                            for x, y in zip(recent6, recent6[1:], strict=False)
                        )
                        last = step.points[-1] if step.points else None
                        row = {
                            "rule": rid,
                            "match_id": match.id,
                            "step": si,
                            "minute": snap.minute,
                            "status": snap.status,
                            "side": side,
                            "line": line,
                            "odd": odd,
                            "fair": fair,
                            "win": res_p > 0,
                            "goals": mine + theirs,
                            "diff": mine - theirs,
                            "red_down": alerts._reds(step.seen, side) > alerts._reds(step.seen, other),
                            "p_now": getattr(last, side) if last else 0.0,
                            "p_other": getattr(last, other) if last else 0.0,
                            "sus70": pressure.sustained_minutes(step.points, side, 70.0),
                            "sus80": pressure.sustained_minutes(step.points, side, 80.0),
                            "peak10": max(
                                [getattr(p, side) for p in step.points if p.minute > snap.minute - 10] or [0.0]
                            ),
                            "fav": None if fav is None else fav == side,
                            "pm_win": None if pm is None else pm[side],
                            "isolated": penalty6 or jump6,
                            "penalty6": penalty6,
                        }
                        for key in ("shots", "shots_on", "shots_in_box", "xg", "corners"):
                            row[f"{key}10"] = win10(step.prefix, side, key)
                            row[f"o_{key}10"] = win10(step.prefix, other, key)
                            row[f"{key}_tot"] = st(snap, side, key)
                            row[f"o_{key}_tot"] = st(snap, other, key)
                        row["poss_tot"] = st(snap, side, "possession")
                        row["shot_min10"] = distinct_minutes(step.prefix, side, "shots")
                        row["shot_on_min10"] = distinct_minutes(step.prefix, side, "shots_on")
                        row["xg_jump10"] = max_jump(step.prefix, side)
                        row["has_box"] = any(
                            "shots_in_box" in ((s.stats or {}).get(side) or {}) for s in step.prefix[-3:]
                        )
                        rows.append(row)
            db.expunge_all()
            if gi % 100 == 0:
                print(f"{gi}/{len(matches)}", flush=True)
        alerts.settle = settle
    with gzip.open(OUT, "wb") as f:
        pickle.dump({"rows": rows, "games": games, "official": official, "since": SINCE, "now": now}, f)
    print("linhas", len(rows), "jogos", len(games), "oficial", {k: len(v) for k, v in official.items()})


if __name__ == "__main__":
    main()
