# ruff: noqa
# mypy: ignore-errors
# Exploração do especialista (27/12/2026, rodada 8): hack_r8_collect.py grava os minutos candidatos; depois
# `cat hack_r8_analyze.py hack_r8_index.py | python -` (o índice usa nomes do analyze).
"""Rodada 8 do analista, passo 2: emulador das regras sobre os minutos candidatos, Tarefa 1 (volume sustentado),
tabela de volume × acerto e análise por índice (Tarefa 2). Lê data/analysis/hack_r8_rows.pkl.gz (passo 1).

Configurações declaradas antes de ver o resultado (por regra; base = regra atual 87 ou 88):
  T1 base + chute do time em 3+ minutos distintos dos últimos 10
  T2 base + chute em 4+ minutos distintos
  T3 sem pressão + chute em 4+ minutos distintos
  T4 sem pressão + chute em 5+ minutos distintos
  T5 base + chute em 3+ minutos + maior salto de xG entre fotos <= 50% do xG 10' (xG 10' > 0)
  T6 sem pressão + chute em 4+ minutos + maior salto <= 50%
  T7 sem pressão + chute no gol em 2+ minutos distintos + maior salto <= 50%
  V1 odd mínima 1,40 · V2 1,50 · V3 1,60 · V4 sem pressão · V5 janela larga (HT 15'-40', FT 70'-85', aborto igual)
  V6 janela larga + sem pressão + odd 1,50 · V7 placar livre (sem empate/-1)
"""

from __future__ import annotations

import gzip
import pickle
import sys
from collections import defaultdict
from datetime import UTC, datetime

sys.path.insert(0, "scripts")
from analyze_hack_rules import SPLIT, metrics  # noqa: E402

LATE = datetime(2026, 12, 20, 3, tzinfo=UTC)
D = pickle.load(gzip.open("data/analysis/hack_r8_rows.pkl.gz", "rb"))
ROWS, GAMES, OFFICIAL = D["rows"], D["games"], D["official"]
WEEKS = (max(g["kickoff"] for g in GAMES.values()) - D["since"]).total_seconds() / (7 * 86400)
BASE = {87: (22, 35), 88: (78, 82)}
WIDE = {87: (15, 40), 88: (70, 85)}

by_game: dict[tuple[int, int], list[dict]] = defaultdict(list)
for r in ROWS:
    by_game[(r["rule"], r["match_id"])].append(r)
for v in by_game.values():
    v.sort(key=lambda r: (r["step"], 0 if r["side"] == "home" else 1))


def aborted(r, a):
    series = GAMES[r["match_id"]]["series"]
    before = [t for (m, _, t) in series[: r["step"] + 1] if m < a]
    start = before[-1] if before else 0
    inside = [t for (m, _, t) in series[: r["step"] + 1] if a <= m]
    return bool(inside) and max(inside) > start


def share_ok(r, limit=0.5):
    return r["xg10"] > 0 and r["xg_jump10"] / r["xg10"] <= limit + 1e-9


def base_ok(r, rule, window=None, pressure=(70.0, 1), min_odd=1.70, focus=True, red=True, abort=True):
    a, b = window or BASE[rule]
    if not a <= r["minute"] <= b:
        return False
    if focus and not (r["diff"] == 0 or r["diff"] == -1):
        return False
    if red and r["red_down"]:
        return False
    if min_odd is not None and r["odd"] < min_odd:
        return False
    if pressure:
        thr, mins = pressure
        sus = r["sus70"] if thr == 70.0 else r["sus80"] if thr == 80.0 else None
        if sus is None:
            raise ValueError(thr)
        if sus < mins:
            return False
    if abort and aborted(r, a):
        return False
    return True


def emulate(rule, extra=None, **kw):
    out = []
    for (rid, mid), rows in by_game.items():
        if rid != rule:
            continue
        for r in rows:
            if base_ok(r, rule, **kw) and (extra is None or extra(r)):
                out.append(entry(r))
                break
    return out


def entry(r):
    return {**r, "profit": (r["odd"] - 1.0) if r["win"] else -1.0, "kickoff": GAMES[r["match_id"]]["kickoff"]}


def parts(entries):
    return (
        metrics(entries),
        metrics([e for e in entries if e["kickoff"] < SPLIT]),
        metrics([e for e in entries if e["kickoff"] >= SPLIT]),
        metrics([e for e in entries if e["kickoff"] >= LATE]),
    )


def passes(d, c):
    return (
        d.get("n", 0) >= 10
        and c.get("n", 0) >= 5
        and d.get("p", 1) < 0.05
        and d.get("excess", 0) > 0
        and c.get("excess", 0) > 0
    )


def line(label, entries):
    a, d, c, l8 = parts(entries)
    flag = "PASSA" if passes(d, c) else ""
    print(
        f"{label:44} n {a.get('n', 0):3} ({a.get('n', 0) / WEEKS:4.1f}/sem) {a.get('hits', 0):3} × {a.get('expected', 0):6.1f} "
        f"acerto {a.get('hit_rate', 0):.0%} casa {a.get('market', 0):.0%} odd {a.get('avg_odd', 0):.2f} "
        f"lucro {a.get('profit', 0):+6.2f} ROI {a.get('roi', 0):+.1%} | desc {d.get('n', 0):3} {d.get('excess', 0):+.3f} "
        f"p {d.get('p', '-')} | conf {c.get('n', 0):3} {c.get('excess', 0):+.3f} p {c.get('p', '-')} | "
        f"20/12+ {l8.get('n', 0):3} {l8.get('excess', 0):+.3f} p {l8.get('p', '-')} {flag}"
    )
    return {"label": label, "all": a, "disc": d, "conf": c, "late": l8, "passes": passes(d, c)}


def validate():
    for rid in (87, 88):
        emu = {(e["match_id"], e["minute"], e["side"]) for e in emulate(rid)}
        off = {(m, mi, s) for (m, mi, s, o, f, p) in OFFICIAL[rid] if o is not None}
        print(
            f"regra {rid}: oficial {len(off)} emulador {len(emu)} iguais {len(emu & off)} "
            f"só oficial {sorted(off - emu)[:5]} só emulador {sorted(emu - off)[:5]}"
        )
        offm = metrics(
            [
                {"profit": p, "fair": f, "odd": o, "match_id": m}
                for (m, mi, s, o, f, p) in OFFICIAL[rid]
                if o is not None
            ]
        )
        print("   oficial:", offm)


NOP = None
PLAN = {
    "T1": dict(extra=lambda r: r["shot_min10"] >= 3),
    "T2": dict(extra=lambda r: r["shot_min10"] >= 4),
    "T3": dict(pressure=NOP, extra=lambda r: r["shot_min10"] >= 4),
    "T4": dict(pressure=NOP, extra=lambda r: r["shot_min10"] >= 5),
    "T5": dict(extra=lambda r: r["shot_min10"] >= 3 and share_ok(r)),
    "T6": dict(pressure=NOP, extra=lambda r: r["shot_min10"] >= 4 and share_ok(r)),
    "T7": dict(pressure=NOP, extra=lambda r: r["shot_on_min10"] >= 2 and share_ok(r)),
    "V1": dict(min_odd=1.40),
    "V2": dict(min_odd=1.50),
    "V3": dict(min_odd=1.60),
    "V4": dict(pressure=NOP),
    "V5": dict(window="wide"),
    "V6": dict(window="wide", pressure=NOP, min_odd=1.50),
    "V7": dict(focus=False),
}


def run_plan():
    out = {}
    for rid in (87, 88):
        print(f"\n=== Regra {rid} ===")
        out[(rid, "atual")] = line(f"{rid} atual", emulate(rid))
        for name, kw in PLAN.items():
            kw = dict(kw)
            if kw.get("window") == "wide":
                kw["window"] = WIDE[rid]
            out[(rid, name)] = line(f"{rid} {name}", emulate(rid, **kw))
    return out


if __name__ == "__main__" and not globals().get("NO_MAIN"):
    print(f"linhas {len(ROWS)} jogos {len(GAMES)} semanas {WEEKS:.1f}")
    validate()
    run_plan()

# Versões refinadas (Tarefa 2), declaradas depois da análise por índice e antes de rodar:
REFINED = {
    "X1 adversário 1+ chute em 10'": dict(extra=lambda r: r["o_shots10"] >= 1),
    "X2 time em foco não é o favorito": dict(extra=lambda r: r["fav"] is False),
    "X3 posse do time no jogo <= 55%": dict(extra=lambda r: r["poss_tot"] <= 55),
}
for rid in (87, 88):
    print(f"\n=== Regra {rid}: refinadas ===")
    line(f"{rid} atual", emulate(rid))
    for name, kw in REFINED.items():
        line(f"{rid} {name}", emulate(rid, **kw))
    # descritivo do volume: de onde vem o acerto maior (odd) — acerto por faixa de odd nas entradas V6
    kw = dict(window=WIDE[rid], pressure=None, min_odd=1.50)
    v6 = emulate(rid, **kw)
    for lo, hi in ((1.5, 1.7), (1.7, 2.0), (2.0, 9.9)):
        line(f"{rid} V6 odd {lo}-{hi}", [e for e in v6 if lo <= e["odd"] < hi])
