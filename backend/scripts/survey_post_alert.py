"""Levantamento descritivo: o que acontece com a odd ao vivo e com a pressão depois de cada alerta (pedido do usuário,
20/12/2026), antes de pensar num "aguardar a odd justa".

**Só descrição. Não soma no N:** nada é registrado (sem exploração, sem regra, sem estudo). Escolher um atraso, um
limite de odd ou um corte de pressão a partir daqui seria uma regra nova, com pré-registro e +1 no N. O estudo lacrado
"quando o gol tende a sair" não é tocado: nenhuma conta cruza a pressão com o gol que saiu depois.

A. Com que frequência a odd ao vivo da fonte muda (fotos gravadas, uma por minuto, `live_odds`):
   - "mais um gol" (total atual + 0,5, escada de gols do jogo e do 1º tempo) e linha principal de escanteios (jogo e
     1º tempo): fração de pares de fotos seguidas (mesma linha, com preço nas duas) em que o preço mudou, e por quantos
     minutos o preço fica igual;
   - trechos sem preço (casa travou ou mercado fora): duração e motivo;
   - o campo de atualização da fonte (`update`): atraso em relação à nossa foto;
   - perto de gol, escanteio e cartão (hora da nossa foto que mostrou o lance): fração de fotos com preço de −3 a +5
     min e a mudança do preço.
   Com `--live N`: amostra em tempo real de `/odds/live` (uma requisição traz todos os jogos), a cada 15 s, no máximo
   N requisições (teto 150), para ver se a odd e o `update` mudam em menos de 1 minuto.

B. Depois de cada disparo das regras de gols e escanteios (entradas reais em `alert_events` e replay das regras 87, 88,
   90, 92, 93 e 96, ativas, e 81, 89, 91 e 95, desligadas), nos minutos +1 a +10: pressão do time em foco, odd e chance
   da casa sem margem no mesmo mercado e na mesma linha, minuto do evento (gol ou escanteio) e se a odd chega a ficar
   maior que no disparo antes dele. Tabela por atraso (+0, +1, +2, +3, +5): entrada no primeiro minuto do atraso, com
   a odd e a linha que a casa oferecia, sem odd mínima, sem repetir as condições.

    docker compose exec -T api-dev python scripts/survey_post_alert.py [--live 120]
"""

from __future__ import annotations

import argparse
import bisect
import json
import sys
import time
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).parent))
from analyze_hack_rules import SINCE, metrics  # noqa: E402

from intellisports.config import get_settings  # noqa: E402
from intellisports.models import AlertEvent, AlertRule, LiveEvent, LiveOdds, LiveSnapshot, Match, as_utc  # noqa: E402
from intellisports.services import alerts, api_football, live_feed, odds_math, replay  # noqa: E402
from intellisports.services.connections import API_FOOTBALL  # noqa: E402
from intellisports.services.credentials import load_secret  # noqa: E402
from intellisports.services.http import HttpResponse, get_json  # noqa: E402

OUT = Path("data/analysis/post_alert.json")
LIVE_OUT = Path("data/analysis/post_alert_live.json")
REPLAY_RULES = (87, 88, 90, 92, 93, 96, 81, 89, 91, 95)
GOAL_TARGETS = ("goals_limit_ft", "goals_limit_ht", "over_main", "next_goal_side")
CORNER_TARGETS = (
    "corners_limit_ft", "corners_limit_ht", "corners_asian_next", "corners_asian_ht", "corners_asian_main",
    "corners_asian_main_ht", "corners_over_main", "next_corner_side", "corner_race",
)  # fmt: skip
OFFSETS = range(0, 11)
DELAYS = (0, 1, 2, 3, 5)
IN_PLAY = ("1H", "2H")
PAIR_MAX_GAP = timedelta(seconds=100)  # duas fotos de odds "seguidas" (o coletor pede a cada ~55–60 s)
RUN_MAX_GAP = timedelta(seconds=150)  # buraco maior na coleta interrompe o trecho (não se sabe o que houve)
LIVE_MAX_CALLS = 150
LIVE_EVERY_SECONDS = 15.0


# --- Ferramentas -----------------------------------------------------------------------------------------------------


def q(values: list[float], digits: int = 3) -> dict[str, Any]:
    if not values:
        return {"n": 0}
    arr = np.array(values, dtype=float)
    return {
        "n": len(values),
        "p10": round(float(np.percentile(arr, 10)), digits),
        "p25": round(float(np.percentile(arr, 25)), digits),
        "median": round(float(np.median(arr)), digits),
        "p75": round(float(np.percentile(arr, 75)), digits),
        "p90": round(float(np.percentile(arr, 90)), digits),
        "max": round(float(arr.max()), digits),
    }


def share(count: int, total: int) -> float | None:
    return round(count / total, 3) if total else None


def family(target: str) -> str:
    return "gols" if target in GOAL_TARGETS else "escanteios"


def event_count(snap: LiveSnapshot, target: str) -> int:
    """Gols (mercados de gols) ou escanteios (mercados de escanteios) somando os dois times."""
    if family(target) == "gols":
        return snap.home_goals + snap.away_goals
    return alerts._count(snap, ("corners",))


def fixed_price(row: LiveOdds | None, target: str, side: str | None, line: float | None) -> tuple[float, float] | None:
    """(odd, chance sem margem) do mesmo mercado, na MESMA linha do disparo; None se não houver preço."""
    if row is None:
        return None
    m = row.markets or {}
    if target in ("next_goal_side", "next_corner_side"):
        nq = m.get("next_goal" if target == "next_goal_side" else "next_corner")
        if not nq or side not in ("home", "away"):
            return None
        keys = ["home", "none", "away"] if target == "next_goal_side" else ["home", "away"]
        fair = odds_math.fair_probabilities([nq[k] for k in keys])
        return float(nq[side]), fair[0] if side == "home" else fair[-1]
    if line is None:
        return None
    if target == "corner_race":
        rq = (m.get("corner_race") or {}).get(str(int(line)))
        if not rq or side not in ("home", "away"):
            return None
        fair = odds_math.fair_probabilities([rq["home"], rq["neither"], rq["away"]])
        return float(rq[side]), fair[0] if side == "home" else fair[2]
    if target in alerts.LIMIT_TARGETS:
        key = {
            "goals_limit_ft": "goals_ladder",
            "goals_limit_ht": "goals_ht_ladder",
            "corners_limit_ft": "corners_ladder",
            "corners_limit_ht": "corners_ht_ladder",
        }[target]
        priced = alerts._ladder_price(m.get(key), line)
        if priced is None and target == "goals_limit_ft":
            return _line_price(m.get("ou"), line)
        return priced
    main_key = {
        "corners_asian_next": "corners",
        "corners_asian_main": "corners",
        "corners_over_main": "corners",
        "corners_asian_ht": "corners_ht",
        "corners_asian_main_ht": "corners_ht",
        "over_main": "ou",
    }.get(target)
    return _line_price(m.get(main_key), line) if main_key else None


def _line_price(mq: dict[str, Any] | None, line: float) -> tuple[float, float] | None:
    if not mq or mq.get("line") is None or abs(float(mq["line"]) - line) > 1e-9:
        return None
    fair = odds_math.fair_probabilities([mq["over"], mq["under"]])
    return float(mq["over"]), fair[0]


# --- A. Frequência de mudança (fotos gravadas) -----------------------------------------------------------------------

MARKETS_A = ("gol_ft", "gol_ht", "canto_ft", "canto_ht")


def a_price(row: LiveOdds, market: str, goals: int) -> tuple[float, tuple[float, ...], float] | None:
    """(linha, preços de todas as seleções, chance sem margem do "mais") do mercado na foto; None se travado/fora."""
    if row.blocked:
        return None
    m = row.markets or {}
    if market in ("gol_ft", "gol_ht"):
        line = goals + 0.5
        lq = (m.get("goals_ladder" if market == "gol_ft" else "goals_ht_ladder") or {}).get(f"{line:g}")
        if not lq and market == "gol_ft":
            ou = m.get("ou")
            lq = ou if ou and ou.get("line") is not None and abs(float(ou["line"]) - line) < 1e-9 else None
        if not lq:
            return None
        keys = ["over", "exactly", "under"] if "exactly" in lq else ["over", "under"]
        prices = tuple(float(lq[k]) for k in keys)
        return line, prices, odds_math.fair_probabilities(list(prices))[0]
    cq = m.get("corners" if market == "canto_ft" else "corners_ht")
    if not cq or cq.get("line") is None:
        return None
    prices = (float(cq["over"]), float(cq["under"]))
    return float(cq["line"]), prices, odds_math.fair_probabilities(list(prices))[0]


class FreqAcc:
    """Acumula as medidas da parte A, jogo a jogo."""

    def __init__(self) -> None:
        self.pairs: dict[str, Counter[str]] = {mk: Counter() for mk in MARKETS_A}
        self.pairs_phase: dict[str, dict[str, Counter[str]]] = {mk: defaultdict(Counter) for mk in MARKETS_A}
        self.stable: dict[str, list[int]] = {mk: [] for mk in MARKETS_A}  # minutos seguidos com o mesmo preço
        self.rows: dict[str, Counter[str]] = {mk: Counter() for mk in MARKETS_A}
        self.runs: dict[str, list[int]] = {mk: [] for mk in MARKETS_A}
        self.run_reason: dict[str, Counter[str]] = {mk: Counter() for mk in MARKETS_A}
        self.run_to_end: dict[str, list[int]] = {mk: [] for mk in MARKETS_A}
        self.lag: list[float] = []
        self.update_pairs: Counter[str] = Counter()
        self.events: dict[str, dict[str, Any]] = {}

    def event_bucket(self, kind: str) -> dict[str, Any]:
        if kind not in self.events:
            self.events[kind] = {
                "n": 0,
                "priced": {mk: defaultdict(Counter) for mk in ("gol_ft", "canto_ft")},
                "reprice_seconds": {mk: [] for mk in ("gol_ft", "canto_ft")},
                "fair_change": {mk: [] for mk in ("gol_ft", "canto_ft")},
                "same_line_odd_change": {mk: [] for mk in ("gol_ft", "canto_ft")},
                "line_moved": {mk: Counter() for mk in ("gol_ft", "canto_ft")},
            }
        return self.events[kind]


def phase_of(status: str, minute: int) -> str:
    if status == "1H":
        return "1º tempo 0–30'" if minute <= 30 else "1º tempo 31–45'"
    return "2º tempo 46–75'" if minute <= 75 else "2º tempo 76'+"


def survey_frequency(acc: FreqAcc, rows: list[LiveOdds], snaps: list[LiveSnapshot], events: list[LiveEvent]) -> None:
    if not rows or not snaps:
        return
    snap_times = [as_utc(s.captured_at) for s in snaps]

    def snap_at(t: datetime) -> LiveSnapshot | None:
        i = bisect.bisect_right(snap_times, t + timedelta(seconds=30)) - 1
        return snaps[i] if i >= 0 else None

    # Cada foto de odds com o estado do jogo (só bola rolando) e o preço de cada mercado.
    states: list[tuple[datetime, LiveOdds, str, int, dict[str, Any]]] = []
    for row in rows:
        t = as_utc(row.captured_at)
        snap = snap_at(t)
        if snap is None or snap.status not in IN_PLAY:
            continue
        goals = (
            row.home_goals + row.away_goals
            if row.home_goals is not None and row.away_goals is not None
            else snap.home_goals + snap.away_goals
        )
        prices = {mk: a_price(row, mk, goals) for mk in MARKETS_A if not (mk.endswith("_ht") and snap.status != "1H")}
        states.append((t, row, snap.status, snap.minute, prices))
        if row.source_update is not None:
            acc.lag.append((t - as_utc(row.source_update)).total_seconds())

    for mk in MARKETS_A:
        offered = any(st[4].get(mk) is not None for st in states)
        if not offered:
            continue  # mercado que a casa não ofereceu neste jogo: não é "travado"
        stable_len = 0
        last_price: tuple[float, tuple[float, ...]] | None = None
        run_len = 0
        run_reasons: set[str] = set()
        seen_priced = False
        prev: tuple[datetime, LiveOdds, str, int, dict[str, Any]] | None = None
        for st in states:
            t, row, status, minute, prices = st
            if mk.endswith("_ht") and status != "1H":
                prev = None
                continue
            price = prices.get(mk)
            acc.rows[mk]["com preço" if price is not None else ("travado" if row.blocked else "fora")] += 1
            contiguous = prev is not None and prev[2] == status and t - prev[0] <= RUN_MAX_GAP
            if not contiguous:
                if run_len and seen_priced:
                    acc.run_reason[mk]["interrompido (buraco na coleta ou fim do tempo)"] += 1
                    acc.run_to_end[mk].append(run_len)
                if stable_len:
                    acc.stable[mk].append(stable_len)
                run_len, run_reasons, stable_len, last_price, seen_priced = 0, set(), 0, None, False
            # Pares seguidos com preço nas duas pontas.
            if prev is not None and contiguous and t - prev[0] <= PAIR_MAX_GAP:
                before = prev[4].get(mk)
                if before is not None and price is not None:
                    if abs(before[0] - price[0]) > 1e-9:
                        acc.pairs[mk]["linha mudou"] += 1
                        acc.pairs_phase[mk][phase_of(status, minute)]["linha mudou"] += 1
                    else:
                        changed = before[1] != price[1]
                        label = "preço mudou" if changed else "preço igual"
                        acc.pairs[mk][label] += 1
                        acc.pairs_phase[mk][phase_of(status, minute)][label] += 1
                        if row.source_update is not None and prev[1].source_update is not None:
                            same_update = row.source_update == prev[1].source_update
                            acc.update_pairs[f"{label}, update {'igual' if same_update else 'mudou'}"] += 1
            # Trechos sem preço.
            if price is None:
                run_len += 1
                run_reasons.add("travado" if row.blocked else "fora")
                if stable_len:
                    acc.stable[mk].append(stable_len)
                stable_len, last_price = 0, None
            else:
                if run_len and seen_priced:
                    acc.runs[mk].append(run_len)
                    acc.run_reason[mk]["e ".join(sorted(run_reasons))] += 1
                run_len, run_reasons = 0, set()
                seen_priced = True
                key = (price[0], price[1])
                if key == last_price:
                    stable_len += 1
                else:
                    if stable_len:
                        acc.stable[mk].append(stable_len)
                    stable_len, last_price = 1, key
            prev = st
        if run_len and seen_priced:
            acc.run_reason[mk]["até o fim do tempo"] += 1
            acc.run_to_end[mk].append(run_len)
        if stable_len:
            acc.stable[mk].append(stable_len)

    # Perto dos lances: hora da nossa foto que mostrou o gol/escanteio; cartão pela hora em que o vimos.
    marks: list[tuple[str, datetime]] = []
    for a, b in zip(snaps, snaps[1:], strict=False):
        if b.status not in IN_PLAY:
            continue
        if b.home_goals + b.away_goals > a.home_goals + a.away_goals:
            marks.append(("gol", as_utc(b.captured_at)))
        if alerts._count(b, ("corners",)) > alerts._count(a, ("corners",)):
            marks.append(("escanteio", as_utc(b.captured_at)))
    for e in events:
        if e.type == "Card":
            marks.append(("cartão", as_utc(e.seen_at)))
    times = [st[0] for st in states]
    for kind, t0 in marks:
        lo = bisect.bisect_left(times, t0 - timedelta(minutes=5))
        hi = bisect.bisect_right(times, t0 + timedelta(minutes=10))
        window = states[lo:hi]
        if not window:
            continue
        bucket = acc.event_bucket(kind)
        bucket["n"] += 1
        for mk in ("gol_ft", "canto_ft"):
            for t, _, _, _, prices in window:
                off = int((t - t0).total_seconds() // 60)
                if -3 <= off <= 5:
                    bucket["priced"][mk][off]["com preço" if prices.get(mk) is not None else "sem preço"] += 1
            before = [st for st in window if t0 - timedelta(minutes=5) <= st[0] <= t0 - timedelta(minutes=2)]
            before_p = [st for st in before if st[4].get(mk) is not None]
            after_p = [st for st in window if st[0] >= t0 and st[4].get(mk) is not None]
            if after_p:
                bucket["reprice_seconds"][mk].append((after_p[0][0] - t0).total_seconds())
            if before_p and after_p:
                b0, a0 = before_p[-1][4][mk], after_p[0][4][mk]
                bucket["fair_change"][mk].append(a0[2] - b0[2])
                if abs(a0[0] - b0[0]) > 1e-9:
                    bucket["line_moved"][mk]["linha mudou"] += 1
                else:
                    bucket["line_moved"][mk]["mesma linha"] += 1
                    bucket["same_line_odd_change"][mk].append(a0[1][0] / b0[1][0] - 1)


def frequency_report(acc: FreqAcc) -> dict[str, Any]:
    out: dict[str, Any] = {"markets": {}}
    for mk in MARKETS_A:
        pairs = acc.pairs[mk]
        same_line = pairs["preço mudou"] + pairs["preço igual"]
        out["markets"][mk] = {
            "fotos_em_jogo": dict(acc.rows[mk]),
            "pares_seguidos": dict(pairs),
            "fração_preço_mudou_mesma_linha": share(pairs["preço mudou"], same_line),
            "por_fase": {
                ph: {
                    "pares": sum(c.values()),
                    "fração_preço_mudou": share(c["preço mudou"], c["preço mudou"] + c["preço igual"]),
                }
                for ph, c in sorted(acc.pairs_phase[mk].items())
            },  # fmt: skip
            "minutos_com_o_mesmo_preço": q([float(x) for x in acc.stable[mk]], 1),
            "trechos_sem_preço_minutos": q([float(x) for x in acc.runs[mk]], 1),
            "trechos_sem_preço_por_tamanho": dict(
                Counter(
                    "1 min" if x == 1 else "2 min" if x == 2 else "3–5 min" if x <= 5 else "6+ min"
                    for x in acc.runs[mk]
                )  # fmt: skip
            ),
            "trechos_sem_preço_motivo": dict(acc.run_reason[mk]),
            "sem_preço_até_o_fim_do_tempo_minutos": q([float(x) for x in acc.run_to_end[mk]], 1),
        }
    out["update_da_fonte"] = {
        "atraso_da_nossa_foto_em_segundos": q(acc.lag, 1),
        "pares": dict(acc.update_pairs),
    }
    ev: dict[str, Any] = {}
    for kind, b in acc.events.items():
        item: dict[str, Any] = {"lances": b["n"]}
        for mk in ("gol_ft", "canto_ft"):
            item[mk] = {
                "fração_com_preço_por_minuto": {
                    f"{off:+d}": share(b["priced"][mk][off]["com preço"], sum(b["priced"][mk][off].values()))
                    for off in range(-3, 6)
                },
                "segundos_até_ter_preço_depois_da_nossa_foto": q(b["reprice_seconds"][mk], 0),
                "linha_antes_e_depois": dict(b["line_moved"][mk]),
                "variação_da_chance_sem_margem_pp": q([x * 100 for x in b["fair_change"][mk]], 1),
                "variação_da_odd_mesma_linha": q(b["same_line_odd_change"][mk], 3),
            }
        ev[kind] = item
    out["perto_dos_lances"] = ev
    return out


# --- B. Depois de cada alerta ----------------------------------------------------------------------------------------


def follow(
    db: Session,
    steps: list[replay.Step],
    i: int,
    match: Match,
    target: str,
    side: str | None,
    line: float | None,
    odd: float,
    fair: float | None,
    profit0: float | None,
    race_n: int,
    max_line_ahead: float | None,
    pressure_by_minute: dict[int, tuple[float, float]],
    settle: Any,
) -> dict[str, Any]:
    snap0 = steps[i].snap
    m0 = snap0.minute
    first_half = snap0.status == "1H"
    ht_target = target in alerts.HT_TARGETS
    base = event_count(snap0, target)
    after = [
        j for j in range(i + 1, len(steps)) if not (ht_target and steps[j].snap.status != "1H")
    ]  # o mercado do 1º tempo acaba no intervalo

    def step_at(k: int, first_at_or_after: bool) -> int | None:
        """Foto do minuto m0+k: a última com minuto ≤ m0+k (trajetória) ou a primeira com minuto ≥ m0+k (atraso)."""
        target_minute = m0 + k
        if first_at_or_after:
            for j in [i, *after]:
                if steps[j].snap.minute >= target_minute:
                    return j if steps[j].snap.minute <= target_minute + 1 else None
            return None
        best: int | None = i
        for j in after:
            if steps[j].snap.minute > target_minute:
                break
            best = j
        if best is None or steps[best].snap.minute < target_minute - 1:
            return None
        return best

    # Pressão do time em foco nos minutos m0..m0+10 (no 1º tempo, só até o 45).
    pressure: list[float | None] = []
    for k in OFFSETS:
        minute = m0 + k
        if side not in ("home", "away") or (first_half and minute > 45) or minute not in pressure_by_minute:
            pressure.append(None)
            continue
        h, a = pressure_by_minute[minute]
        pressure.append(h if side == "home" else a)

    # Evento (gol ou escanteio de qualquer time) depois do disparo, até o fim do tempo do mercado.
    event_minute: int | None = None
    for j in after:
        if event_count(steps[j].snap, target) > base:
            event_minute = steps[j].snap.minute - m0
            break

    # Odd e chance da casa na mesma linha, a cada minuto, até o evento.
    traj: list[dict[str, Any]] = []
    best_gain: float | None = None
    first_higher: int | None = None
    for k in OFFSETS:
        if k == 0:
            continue
        if event_minute is not None and event_minute <= k:
            traj.append({"state": "evento"})
            continue
        jk = step_at(k, False)
        if jk is None:
            traj.append({"state": "fim/sem foto"})
            continue
        price = fixed_price(steps[jk].market, target, side, line)
        if price is None:
            traj.append({"state": "sem preço"})
            continue
        ratio = price[0] / odd - 1
        dfair = None if fair is None else price[1] - fair
        state = "subiu" if ratio > 1e-9 else "caiu" if ratio < -1e-9 else "igual"
        traj.append({"state": state, "ratio": ratio, "dfair": dfair})
        if best_gain is None or ratio > best_gain:
            best_gain = ratio
        if ratio > 1e-9 and first_higher is None:
            first_higher = k

    # Entrada com atraso: primeira foto do minuto m0+d, odd e linha que a casa oferecia; sem repetir as condições.
    delays: dict[int, dict[str, Any]] = {}
    for d in DELAYS:
        if d == 0:
            delays[0] = {"state": "entrada", "odd": odd, "fair": fair, "profit": profit0}
            continue
        if event_minute is not None and event_minute <= d:
            delays[d] = {"state": "evento antes"}
            continue
        jd = step_at(d, True)
        if jd is None:
            delays[d] = {"state": "fim/sem foto"}
            continue
        sj = steps[jd]
        dline, dodd, dfair = alerts.market_at(sj.market, target, side, sj.snap, race_n, max_line_ahead)
        if dodd is None:
            delays[d] = {"state": "sem preço"}
            continue
        delays[d] = {
            "state": "entrada",
            "odd": dodd,
            "fair": dfair,
            "profit": settle(sj.at, sj.snap, target, side, dline, dodd, dfair),
        }
    return {
        "match_id": match.id,
        "minute": m0,
        "family": family(target),
        "target": target,
        "odd": odd,
        "fair": fair,
        "pressure": pressure,
        "traj": traj,
        "event_minute": event_minute,
        "best_gain": best_gain,
        "first_higher": first_higher,
        "delays": delays,
    }


def summarize(tracks: list[dict[str, Any]]) -> dict[str, Any]:
    if not tracks:
        return {"disparos": 0}
    out: dict[str, Any] = {"disparos": len(tracks), "jogos": len({t["match_id"] for t in tracks})}
    out["odd_média_no_disparo"] = round(sum(t["odd"] for t in tracks) / len(tracks), 2)
    # Pressão.
    ptab: dict[str, Any] = {}
    for k in OFFSETS:
        vals = [t["pressure"][k] for t in tracks if t["pressure"][k] is not None]
        ptab[f"+{k}"] = {
            **{key: v for key, v in q(vals, 1).items() if key in ("n", "p25", "median", "p75")},
            "fração_50+": share(sum(1 for v in vals if v >= 50), len(vals)),
            "fração_70+": share(sum(1 for v in vals if v >= 70), len(vals)),
        }
    out["pressão_do_time_em_foco"] = ptab
    # Odd na mesma linha.
    otab: dict[str, Any] = {}
    for k in range(1, 11):
        states = Counter(t["traj"][k - 1]["state"] for t in tracks)
        priced = [t["traj"][k - 1] for t in tracks if "ratio" in t["traj"][k - 1]]
        otab[f"+{k}"] = {
            "estados": dict(states),
            "com_preço": len(priced),
            "fração_subiu": share(sum(1 for p in priced if p["ratio"] > 1e-9), len(priced)),
            "fração_caiu": share(sum(1 for p in priced if p["ratio"] < -1e-9), len(priced)),
            "fração_igual": share(sum(1 for p in priced if abs(p["ratio"]) <= 1e-9), len(priced)),
            "variação_mediana_da_odd": q([p["ratio"] for p in priced], 3).get("median"),
            "variação_mediana_da_chance_pp": q([p["dfair"] * 100 for p in priced if p["dfair"] is not None], 1).get(
                "median"
            ),
        }
    out["odd_na_mesma_linha"] = otab
    # Momento do evento.
    mins = [t["event_minute"] for t in tracks]
    happened = [m for m in mins if m is not None]
    out["evento"] = {
        "saiu_até_o_fim_do_tempo_do_mercado": share(len(happened), len(mins)),
        **{f"até_+{k}": share(sum(1 for m in happened if m <= k), len(mins)) for k in (1, 2, 3, 5, 10)},
        "minutos_até_o_evento_quando_saiu": q([float(m) for m in happened], 1),
    }
    # A odd chega a ficar maior que no disparo antes do evento?
    priced_once = [t for t in tracks if t["best_gain"] is not None]
    higher = [t for t in priced_once if t["best_gain"] > 1e-9]
    out["odd_maior_antes_do_evento"] = {
        "com_preço_em_algum_minuto": len(priced_once),
        "fração_ficou_maior": share(len(higher), len(priced_once)),
        "ganho_máximo_quando_ficou_maior": q([t["best_gain"] for t in higher], 3),
        "primeiro_minuto_maior": q([float(t["first_higher"]) for t in higher], 1),
        "fração_5%+_maior": share(sum(1 for t in priced_once if t["best_gain"] >= 0.05), len(priced_once)),
    }
    # Atraso.
    dtab: dict[str, Any] = {}
    for d in DELAYS:
        states = Counter(t["delays"][d]["state"] for t in tracks)
        rows = [
            {"profit": t["delays"][d]["profit"], "fair": t["delays"][d]["fair"], "odd": t["delays"][d]["odd"]}
            for t in tracks
            if t["delays"][d]["state"] == "entrada"
        ]
        dtab[f"+{d}"] = {"estados": dict(states), **metrics(rows)}
    out["por_atraso"] = dtab
    return out


# --- C. Amostra em tempo real ----------------------------------------------------------------------------------------


def live_sample(db: Session, calls: int) -> dict[str, Any]:
    calls = min(calls, LIVE_MAX_CALLS)
    settings = get_settings()
    key = load_secret(db, settings, API_FOOTBALL)
    now = datetime.now(UTC)
    quota_before = api_football.quota_left(db, now)
    headers_seen: dict[str, str] = {}

    def fetch(url: str, headers: dict[str, str] | None = None) -> HttpResponse:
        response = get_json(url, headers=headers)
        headers_seen.clear()
        headers_seen.update({k.lower(): v for k, v in response.headers.items()})
        return response

    tracked: list[int] = []
    polls: dict[int, list[dict[str, Any]]] = defaultdict(list)
    made = 0
    rate_limited = 0
    started = time.monotonic()
    while made < calls and time.monotonic() - started < 30 * 60:
        t = datetime.now(UTC)
        try:
            items = api_football.call(db, key, "/odds/live", t, fetch)
        except api_football.ApiFootballError as error:
            made += 1
            if error.code == "rate_limited":
                rate_limited += 1
                if rate_limited >= 2:
                    break
                time.sleep(60)
                continue
            print(f"parou: {error.code}")
            break
        made += 1
        if made == 1 and not items:
            print("nenhum jogo com odds ao vivo na fonte agora")
            break
        for item in items:
            fid = int((item.get("fixture") or {}).get("id") or 0)
            if fid not in tracked and len(tracked) < 3:
                parsed = live_feed.parse_live_odds(item, 0, t)
                if parsed.markets.get("goals_ladder") and not parsed.blocked:
                    tracked.append(fid)
            if fid in tracked:
                parsed = live_feed.parse_live_odds(item, 0, t)
                polls[fid].append(
                    {
                        "t": t,
                        "update": str(item.get("update")),
                        "minute": parsed.minute,
                        "blocked": parsed.blocked,
                        "markets": json.dumps(parsed.markets, sort_keys=True),
                        "goals": (parsed.home_goals or 0) + (parsed.away_goals or 0),
                        "gol": a_price(parsed, "gol_ft", (parsed.home_goals or 0) + (parsed.away_goals or 0)),
                        "canto": a_price(parsed, "canto_ft", 0),
                    }
                )
        if not tracked:
            print("nenhum jogo com a escada de gols ao vivo agora")
            break
        per_minute = headers_seen.get("x-ratelimit-remaining")
        wait = LIVE_EVERY_SECONDS
        if per_minute is not None and per_minute.isdigit() and int(per_minute) < 30:
            wait = 60.0  # o IP é compartilhado e o coletor está rodando: recua
        time.sleep(wait)
    out: dict[str, Any] = {
        "requisições": made,
        "cota_antes": quota_before,
        "cota_depois": api_football.quota_left(db, datetime.now(UTC)),
        "429": rate_limited,
        "jogos": {},
    }
    for fid, rows in polls.items():
        pairs = list(zip(rows, rows[1:], strict=False))
        upd_changes = [b["t"] for a, b in pairs if a["update"] != b["update"]]
        intervals = [(b - a).total_seconds() for a, b in zip(upd_changes, upd_changes[1:], strict=False)]
        mk_changes = [b["t"] for a, b in pairs if a["markets"] != b["markets"]]
        mk_intervals = [(b - a).total_seconds() for a, b in zip(mk_changes, mk_changes[1:], strict=False)]

        def changed(field: str, pairs: list[tuple[dict[str, Any], dict[str, Any]]] = pairs) -> tuple[int, int]:
            both = [(a, b) for a, b in pairs if a[field] is not None and b[field] is not None]
            same_line = [(a, b) for a, b in both if a[field][0] == b[field][0]]
            return sum(1 for a, b in same_line if a[field][1] != b[field][1]), len(same_line)

        gol_ch, gol_n = changed("gol")
        canto_ch, canto_n = changed("canto")
        out["jogos"][str(fid)] = {
            "fotos": len(rows),
            "minutos": [rows[0]["minute"], rows[-1]["minute"]],
            "fração_pares_update_mudou": share(len(upd_changes), len(pairs)),
            "segundos_entre_updates": q(intervals, 0),
            "fração_pares_algum_mercado_mudou": share(len(mk_changes), len(pairs)),
            "segundos_entre_mudanças_de_mercado": q(mk_intervals, 0),
            "fração_pares_mais_um_gol_mudou": share(gol_ch, gol_n),
            "fração_pares_canto_principal_mudou": share(canto_ch, canto_n),
            "fotos_travadas": sum(1 for r in rows if r["blocked"]),
        }
    return out


# --- Principal -------------------------------------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", type=int, default=0, help="amostra em tempo real: número máximo de requisições")
    parser.add_argument("--only-live", action="store_true", help="só a amostra em tempo real (saída à parte)")
    args = parser.parse_args()
    now = datetime.now(UTC)
    if args.only_live:
        with Session(create_engine(get_settings().database_url.get_secret_value())) as db:
            sample = live_sample(db, args.live or LIVE_MAX_CALLS)
        LIVE_OUT.parent.mkdir(parents=True, exist_ok=True)
        LIVE_OUT.write_text(json.dumps(sample, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(json.dumps(sample, ensure_ascii=False, indent=1, default=str))
        return
    engine = create_engine(get_settings().database_url.get_secret_value())
    report: dict[str, Any] = {
        "aviso": (
            "Levantamento descritivo: não soma no N. Escolher atraso, odd ou corte de pressão a partir daqui seria "
            "regra nova, com pré-registro e +1 no N."
        ),
        "since": SINCE.isoformat(),
    }
    with Session(engine) as db:
        if args.live:
            report["tempo_real"] = live_sample(db, args.live)
            print(json.dumps(report["tempo_real"], ensure_ascii=False, indent=1, default=str))
        rules = {r.id: r for r in db.scalars(select(AlertRule))}
        configs = {rid: alerts.RuleConfig.model_validate(rules[rid].config) for rid in REPLAY_RULES}
        acc = FreqAcc()
        real: list[dict[str, Any]] = []
        replayed: dict[int, list[dict[str, Any]]] = {rid: [] for rid in REPLAY_RULES}
        info: Counter[str] = Counter()
        cache: dict[tuple[Any, ...], float | None] = {}
        matches = replay.finished_matches(db, SINCE, now - timedelta(hours=3))
        for gi, match in enumerate(matches, 1):
            steps = replay.load_steps(db, match)
            with alerts.snapshot_cache():
                snaps = alerts._corner_snapshots(db, match.id)
                odds_rows = list(
                    db.scalars(select(LiveOdds).where(LiveOdds.match_id == match.id).order_by(LiveOdds.captured_at))
                )
                ev_query = select(LiveEvent).where(LiveEvent.match_id == match.id, LiveEvent.source == "api_football")
                events = list(db.scalars(ev_query))
                survey_frequency(acc, odds_rows, snaps, events)
                if not steps:
                    info["sem fotos"] += 1
                    db.expunge_all()
                    continue
                info["jogos"] += 1
                pressure_by_minute = {p.minute: (p.home, p.away) for p in steps[-1].points}

                def settle(at: datetime, snap: LiveSnapshot, target: str, side: str | None, line: float | None,
                           odd: float, fair: float | None, mid: int = match.id) -> float | None:  # fmt: skip
                    ck = (mid, at, target, side, line, odd)
                    if ck not in cache:
                        alert = AlertEvent(
                            rule_id=0, match_id=mid, at=at, minute=snap.minute, home_goals=snap.home_goals,
                            away_goals=snap.away_goals, message="", side=side, market=target, line=line, odd=odd,
                            fair=fair,
                        )  # fmt: skip
                        cache[ck] = alerts.settle(db, alert)
                    return cache[ck]

                step_times = [s.at for s in steps]
                # Entradas reais.
                for ev in db.scalars(
                    select(AlertEvent).where(
                        AlertEvent.match_id == match.id,
                        AlertEvent.market.in_(GOAL_TARGETS + CORNER_TARGETS),
                        AlertEvent.odd.is_not(None),
                    )
                ):
                    i = bisect.bisect_right(step_times, as_utc(ev.at) + timedelta(seconds=5)) - 1
                    if i < 0 or ev.odd is None or ev.market is None:
                        info["real sem foto"] += 1
                        continue
                    cfg = rules.get(ev.rule_id)
                    rc = alerts.RuleConfig.model_validate(cfg.config) if cfg is not None else None
                    race_n = int(ev.line) if ev.market == "corner_race" and ev.line is not None else 5
                    track = follow(
                        db, steps, i, match, ev.market, ev.side, ev.line, ev.odd, ev.fair, alerts.settle(db, ev),
                        race_n, rc.max_line_ahead if rc else None, pressure_by_minute, settle,
                    )  # fmt: skip
                    track["rule_id"] = ev.rule_id
                    real.append(track)
                # Replay das regras (mesma lógica de replay.replay_steps, guardando a foto do disparo).
                for rid, config in configs.items():
                    last_fired: int | None = None
                    needs_fav = bool(config.scenarios) or config.pressure_side == "favorite"
                    favorite = (alerts.favorite_of(db, match) or "unknown") if needs_fav else None
                    for i, step in enumerate(steps):
                        snap = step.snap
                        check = alerts.check(config, step.prefix, step.points, step.seen, step.possession, favorite)
                        if not check.ok:
                            continue
                        if last_fired is not None and snap.minute - last_fired < config.cooldown_minutes:
                            continue
                        line, odd, fair = alerts.market_at(
                            step.market, config.target, check.side, snap, config.race_n, config.max_line_ahead
                        )
                        if odd is None or not alerts.price_ok(config, odd):
                            continue
                        last_fired = snap.minute
                        profit = settle(step.at, snap, config.target, check.side, line, odd, fair)
                        replayed[rid].append(
                            follow(
                                db,
                                steps,
                                i,
                                match,
                                config.target,
                                check.side,
                                line,
                                odd,
                                fair,
                                profit,
                                config.race_n,
                                config.max_line_ahead,
                                pressure_by_minute,
                                settle,
                            )  # fmt: skip
                        )
            db.expunge_all()
            if gi % 50 == 0:
                print(f"{gi}/{len(matches)} jogos", flush=True)

        report["jogos"] = len(matches)
        report["info"] = dict(info)
        report["A_frequência_gravada"] = frequency_report(acc)
        all_replay = [t for rows in replayed.values() for t in rows]
        report["B_real"] = {fam: summarize([t for t in real if t["family"] == fam]) for fam in ("gols", "escanteios")}
        report["B_real"]["por_mercado"] = dict(Counter(t["target"] for t in real))
        report["B_replay"] = {
            fam: summarize([t for t in all_replay if t["family"] == fam]) for fam in ("gols", "escanteios")
        }
        report["B_replay_por_regra"] = {
            f"{rid} {rules[rid].name} ({'ativa' if rules[rid].active else 'desligada'})": summarize(rows)
            for rid, rows in replayed.items()
        }
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(json.dumps({k: report[k] for k in ("jogos", "info")}, ensure_ascii=False))
        print(f"→ {OUT}")


if __name__ == "__main__":
    main()
