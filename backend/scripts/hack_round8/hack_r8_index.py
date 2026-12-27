# ruff: noqa
# mypy: ignore-errors
# Exploração do especialista (27/12/2026, rodada 8): hack_r8_collect.py grava os minutos candidatos; depois
# `cat hack_r8_analyze.py hack_r8_index.py | python -` (o índice usa nomes do analyze).
"""Rodada 8, Tarefa 2: análise por índice. Cortes (tercis) tirados só da descoberta; sobra = acerto − fair, z robusto
por jogo (resíduos somados por jogo). Base: todos os minutos candidatos da regra sem a pressão (janela, placar empate
ou −1, sem um a menos, odd 1,70+, aborto), e os sinais da regra atual (ganhas × perdidas)."""

from __future__ import annotations

import math
from collections import defaultdict

FEATS = [
    "p_now",
    "peak10",
    "sus70",
    "p_other",
    "shots10",
    "shots_on10",
    "shots_in_box10",
    "xg10",
    "corners10",
    "o_shots10",
    "o_shots_on10",
    "o_xg10",
    "shots_tot",
    "shots_on_tot",
    "xg_tot",
    "o_xg_tot",
    "o_shots_tot",
    "poss_tot",
    "corners_tot",
    "diff",
    "goals",
    "minute",
    "odd",
    "fair",
    "pm_win",
    "shot_min10",
    "shot_on_min10",
    "xg_share",
    "xg_minus_o10",
    "shots_minus_o10",
]
BOOLS = ["fav", "isolated", "penalty6"]


def enrich(r):
    r["xg_share"] = (r["xg_jump10"] / r["xg10"]) if r["xg10"] > 0 else None
    r["xg_minus_o10"] = r["xg10"] - r["o_xg10"]
    r["shots_minus_o10"] = r["shots10"] - r["o_shots10"]
    return r


def cluster(rows):
    if not rows:
        return {"n": 0}
    g = defaultdict(float)
    for r in rows:
        g[r["match_id"]] += (1.0 if r["win"] else 0.0) - r["fair"]
    s = sum(g.values())
    var = sum(v * v for v in g.values())
    z = s / math.sqrt(var) if var > 0 else 0.0
    return {
        "n": len(rows),
        "games": len(g),
        "hit": sum(r["win"] for r in rows) / len(rows),
        "fair": sum(r["fair"] for r in rows) / len(rows),
        "exc": s / len(rows),
        "z": z,
    }


def fmt(m):
    if not m.get("n"):
        return "      -      "
    return f"n{m['n']:5} j{m['games']:4} {m['hit']:.0%}×{m['fair']:.0%} {m['exc']:+.3f} z{m['z']:+.1f}"


def buckets(rows, feat):
    disc = [r for r in rows if r["kickoff"] < SPLIT and r[feat] is not None]
    vals = sorted(r[feat] for r in disc)
    if not vals:
        return []
    q1, q2 = vals[len(vals) // 3], vals[2 * len(vals) // 3]
    if q1 == q2:
        cuts = [(f"<= {q1:g}", lambda x: x <= q1), (f"> {q1:g}", lambda x: x > q1)]
    else:
        cuts = [
            (f"<= {q1:g}", lambda x: x <= q1),
            (f"{q1:g}–{q2:g}", lambda x: q1 < x <= q2),
            (f"> {q2:g}", lambda x: x > q2),
        ]
    return cuts


def index_analysis(rid):
    cand = []
    for (r_id, mid), rows in by_game.items():
        if r_id != rid:
            continue
        for r in rows:
            if base_ok(r, rid, pressure=None):
                cand.append(enrich({**r, "kickoff": GAMES[mid]["kickoff"]}))
    print(
        f"\n##### Regra {rid}: {len(cand)} minutos candidatos (sem pressão), {len({r['match_id'] for r in cand})} jogos"
    )
    print(f"{'':28} {'descoberta':40} {'conferência':40} {'20/12+':40}")
    print(
        "todos".ljust(28),
        fmt(cluster([r for r in cand if r["kickoff"] < SPLIT])),
        fmt(cluster([r for r in cand if r["kickoff"] >= SPLIT])),
        fmt(cluster([r for r in cand if r["kickoff"] >= LATE])),
    )
    for feat in FEATS:
        for label, fn in buckets(cand, feat):
            sub = [r for r in cand if r[feat] is not None and fn(r[feat])]
            print(
                f"{feat + ' ' + label:28}",
                fmt(cluster([r for r in sub if r["kickoff"] < SPLIT])),
                fmt(cluster([r for r in sub if r["kickoff"] >= SPLIT])),
                fmt(cluster([r for r in sub if r["kickoff"] >= LATE])),
            )
    for feat in BOOLS:
        for val in (True, False):
            sub = [r for r in cand if r[feat] is val]
            print(
                f"{feat + ' ' + str(val):28}",
                fmt(cluster([r for r in sub if r["kickoff"] < SPLIT])),
                fmt(cluster([r for r in sub if r["kickoff"] >= SPLIT])),
                fmt(cluster([r for r in sub if r["kickoff"] >= LATE])),
            )
    sig = [enrich(e) for e in emulate(rid)]
    won, lost = [e for e in sig if e["win"]], [e for e in sig if not e["win"]]
    print(f"\nSinais da regra {rid}: {len(won)} ganhas, {len(lost)} perdidas — médias (ganhas | perdidas)")
    for feat in FEATS + BOOLS:

        def avg(xs):
            v = [float(x[feat]) for x in xs if x[feat] is not None]
            return sum(v) / len(v) if v else float("nan")

        print(f"   {feat:18} {avg(won):7.3f} | {avg(lost):7.3f}")


if __name__ == "__main__":
    for rid in (87, 88):
        index_analysis(rid)
