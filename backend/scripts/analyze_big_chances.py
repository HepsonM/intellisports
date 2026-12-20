"""Analista: "chance clara" e ritmo de chances antes do gol (pedido do usuário, 20/12/2026).

"No Flashscore aparece 'Chance de gol' depois de um lance muito perigoso e no geral sai o gol." A fonte não manda esse
evento; o selo "Chance clara" (`live_insights.big_chances`) é um proxy: o xG do time sobe 0,30+ entre duas fotos
seguidas (até 2 min entre elas) sem gol do time. Mede, nos jogos gravados desde 25/11/2026 (fotos e odds ao vivo da
API-Football, as mesmas do replay das regras):

1. depois de cada chance clara (foto em que o selo aparece, minuto m): gol de qualquer time e do time da chance nos 5 e
   10 min seguintes, contra a base do modelo ao vivo v2 (placar, minuto, força pré-jogo e expulsões, sem a pressão); e
   "mais um gol até o fim" e "próximo gol do time" contra a casa sem margem na odd da foto da chance (e na foto
   anterior, para ver se a casa já reagiu); quantas vezes a casa está travada nesse minuto;
2. ritmo: xG do time nos últimos 5 e 10 min e nº de chances claras nos últimos 10 e 15 min, em faixas, com gol nos
   10 min seguintes contra o v2 e "mais um gol até o fim" contra a casa;
3. lucro hipotético de 1 unidade na odd do minuto (mais um gol no jogo; próximo gol do time), descoberta até 11/12 e
   conferência depois. "Passou" só com acerto acima da casa sem margem nas duas metades com p < 0,05 e lucro > 0 na
   conferência.

A pergunta do ritmo se sobrepõe ao estudo lacrado "quando o gol tende a sair" (`0b11eba3`): este script não lê nem
calcula nada dele (outra régua, outros jogos misturados, só descritivo). Exploração: soma 1 no N
(`explore_big_chances_v1`); nada daqui vira regra sem registro novo, que vale só daqui para frente.

    docker compose exec api-dev python scripts/analyze_big_chances.py [--register]
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).parent))
from analyze_hack_rules import SINCE, SPLIT, metrics  # noqa: E402

from intellisports.config import get_settings  # noqa: E402
from intellisports.models import (  # noqa: E402
    AlertEvent,
    LiveEvent,
    LiveOdds,
    LiveSnapshot,
    ProtocolRegistration,
    User,
    as_utc,
)
from intellisports.services import alerts, live, live_insights, live_model, replay  # noqa: E402

OUT = Path("data/analysis/big_chances.json")
SIDES = ("home", "away")
PLAY = ("1H", "2H")
COOLDOWN = 10  # minutos de jogo entre duas entradas da mesma variação (por time; no "mais um gol", por jogo)
WAIT_PRICE = 3  # chance clara sem preço na foto: espera até 3 min por uma odd (variação própria)
MAX_GAP = 4  # buraco de 4+ min nas fotos dentro da janela: o desfecho não é confiável


@dataclass
class Row:
    """Um time numa foto do jogo, com o que se sabia até ela e o que aconteceu depois."""

    match_id: int
    late: bool
    j: int
    minute: int
    clock: float
    side: str
    at: datetime
    chance: float  # salto de xG da chance clara nesta foto (0 = não houve)
    xg5: float | None
    xg10: float | None
    ch10: int
    ch15: int
    out: dict[str, bool | None]  # any5, any10, team5, team10, any_end, team_next
    model: dict[str, float]  # any5, any10, team5, team10, any_end, team_next
    mkt_any: tuple[float | None, float | None, float | None]  # (linha, odd, chance sem margem)
    mkt_team: tuple[float | None, float | None, float | None]
    mkt_state: str  # "ok", "travado", "sem foto de odds", "sem o mercado"
    diff: int = 0  # gols do time − gols do adversário na foto
    prev_any_fair: float | None = None
    prev_team_fair: float | None = None


def clock_of(snaps: list[LiveSnapshot]) -> list[float]:
    """Minuto corrido de jogo (com acréscimos): no 2º tempo soma os acréscimos do 1º, para a janela atravessar."""
    extra1 = max((s.extra or 0 for s in snaps if s.status == "1H"), default=0)
    out = []
    for s in snaps:
        base = s.minute + (s.extra or 0)
        out.append(float(base + extra1 if s.status in ("2H", "HT") and s.minute > 45 else base))
    return out


def goals(snap: LiveSnapshot, side: str | None) -> int:
    if side == "home":
        return snap.home_goals
    if side == "away":
        return snap.away_goals
    return snap.home_goals + snap.away_goals


def market_state(odds: list[LiveOdds], at: datetime) -> str:
    before = [o for o in odds if as_utc(o.captured_at) <= at]
    if not before:
        return "sem foto de odds"
    if before[-1].blocked:
        return "travado"
    if at - as_utc(before[-1].captured_at) > alerts.MARKET_MAX_AGE:
        return "sem foto de odds"
    return "ok"


def window_outcome(
    snaps: list[LiveSnapshot], clock: list[float], j: int, minutes: int, side: str | None, final: LiveSnapshot
) -> bool | None:
    """Gol (que valeu no fim) nos próximos `minutes` minutos de jogo; None com buraco nas fotos."""
    cur = snaps[j]
    prev_clock = clock[j]
    hit = False
    for k in range(j + 1, len(snaps)):
        s = snaps[k]
        if s.status in alerts.FINAL_STATUSES:
            return hit  # o jogo acabou dentro da janela
        if s.status not in PLAY:
            continue
        if not hit and clock[k] - prev_clock >= MAX_GAP and prev_clock - clock[j] < minutes:
            return None  # buraco na coleta dentro da janela
        prev_clock = clock[k]
        if clock[k] - clock[j] > minutes:
            return hit
        if goals(s, side) > goals(cur, side) and goals(final, side) > goals(cur, side):
            hit = True
    return hit


def next_scorer(snaps: list[LiveSnapshot], j: int) -> str | None:
    cur = snaps[j]
    for s in snaps[j + 1 :]:
        if s.home_goals > cur.home_goals:
            return "home"
        if s.away_goals > cur.away_goals:
            return "away"
    return None


def match_rows(db: Session, match: Any) -> tuple[list[Row], dict[str, int]]:
    info: Counter[str] = Counter()
    snaps = list(
        db.scalars(
            select(LiveSnapshot)
            .where(LiveSnapshot.match_id == match.id, LiveSnapshot.source == replay.SOURCE)
            .order_by(LiveSnapshot.captured_at)
        )
    )
    final = next((s for s in snaps if s.status in alerts.FINAL_STATUSES), None)
    if final is None:
        info["sem foto final"] += 1
        return [], dict(info)
    snaps = [s for s in snaps if s.status in (*PLAY, "HT") or s is final]
    if not any(live_insights._has(s, "xg") for s in snaps):
        info["sem xG"] += 1
        return [], dict(info)
    odds = list(db.scalars(select(LiveOdds).where(LiveOdds.match_id == match.id).order_by(LiveOdds.captured_at)))
    events = list(
        db.scalars(select(LiveEvent).where(LiveEvent.match_id == match.id, LiveEvent.source == replay.SOURCE))
    )
    reds = [e for e in events if e.type == "Card" and "Red" in (e.detail or "")]
    (lh, la), _ = live.prematch_lambdas(db, match)
    clock = clock_of(snaps)
    late = as_utc(match.kickoff_utc) >= SPLIT
    chances: dict[str, list[tuple[int, float]]] = {"home": [], "away": []}  # (índice da foto, salto)
    rows: list[Row] = []
    for j in range(1, len(snaps)):
        snap = snaps[j]
        for _minute, side, jump in live_insights.big_chances([snaps[j - 1], snap]):
            chances[side].append((j, jump))
        if snap.status not in PLAY or not live_insights._has(snap, "xg"):
            continue
        at = as_utc(snap.captured_at)
        seen = [e for e in reds if as_utc(e.seen_at) <= at]
        rh = sum(1 for e in seen if e.side == "home")
        ra = sum(1 for e in seen if e.side == "away")
        w5 = live_model.display_window_goals(lh, la, snap.status, snap.minute, snap.extra, snap.home_goals,
                                             snap.away_goals, rh, ra, minutes=5)  # fmt: skip
        w10 = live_model.display_window_goals(lh, la, snap.status, snap.minute, snap.extra, snap.home_goals,
                                              snap.away_goals, rh, ra, minutes=10)  # fmt: skip
        probs = live_model.display_probabilities(
            lh, la, snap.status, snap.minute, snap.extra, snap.home_goals, snap.away_goals, rh, ra
        )
        if w5 is None or w10 is None:
            continue
        row_mkt = replay._market_row(odds, at)
        state = market_state(odds, at)
        prev_row = replay._market_row(odds, as_utc(snaps[j - 1].captured_at))
        prefix = snaps[: j + 1]
        any_out = {
            "any5": window_outcome(snaps, clock, j, 5, None, final),
            "any10": window_outcome(snaps, clock, j, 10, None, final),
            "any_end": goals(final, None) > goals(snap, None),
        }
        scorer = next_scorer(snaps, j)
        for si, side in enumerate(SIDES):
            ms = [(snaps[k].minute, jump) for k, jump in chances[side] if k <= j]
            jump_here = next((jump for k, jump in chances[side] if k == j), 0.0)
            m_any = alerts.market_at(row_mkt, "goals_limit_ft", None, snap)
            m_team = alerts.market_at(row_mkt, "next_goal_side", side, snap)
            st = "sem o mercado" if state == "ok" and m_any[1] is None else state
            p5 = (w5[0], w5[1])
            p10 = (w10[0], w10[1])
            row = Row(
                match_id=match.id,
                late=late,
                j=j,
                minute=snap.minute,
                clock=clock[j],
                side=side,
                at=at,
                chance=jump_here,
                xg5=alerts._window_sum(prefix, side, "xg", snap.minute, 5),
                xg10=alerts._window_sum(prefix, side, "xg", snap.minute, 10),
                ch10=sum(1 for m, _ in ms if snap.minute - 10 < m <= snap.minute),
                ch15=sum(1 for m, _ in ms if snap.minute - 15 < m <= snap.minute),
                out={
                    **any_out,
                    "team5": window_outcome(snaps, clock, j, 5, side, final),
                    "team10": window_outcome(snaps, clock, j, 10, side, final),
                    "team_next": scorer == side,
                },
                model={
                    "any5": 1 - (1 - p5[0]) * (1 - p5[1]),
                    "any10": 1 - (1 - p10[0]) * (1 - p10[1]),
                    "team5": p5[si],
                    "team10": p10[si],
                    "any_end": 1 - probs.no_more_goals,
                    "team_next": probs.next_goal_home if side == "home" else probs.next_goal_away,
                },
                mkt_any=m_any,
                mkt_team=m_team,
                mkt_state=st,
                diff=(snap.home_goals - snap.away_goals) * (1 if side == "home" else -1),
            )
            if jump_here:
                row.prev_any_fair = alerts.market_at(prev_row, "goals_limit_ft", None, snaps[j - 1])[2]
                row.prev_team_fair = alerts.market_at(prev_row, "next_goal_side", side, snaps[j - 1])[2]
            rows.append(row)
    info["jogos usados"] += 1
    return rows, dict(info)


def rate(rows: list[Row], key: str, base: str = "model") -> dict[str, Any]:
    """Frequência do desfecho contra a soma das chances do modelo v2 (ou da casa sem margem), z unilateral."""
    pairs = []
    for r in rows:
        o = r.out.get(key)
        if o is None:
            continue
        if base == "model":
            p = r.model[key]
        else:
            p = (r.mkt_any if key == "any_end" else r.mkt_team)[2]
            if p is None:
                continue
        pairs.append((bool(o), p))
    if not pairs:
        return {"n": 0}
    hits = sum(o for o, _ in pairs)
    exp = sum(p for _, p in pairs)
    var = sum(p * (1 - p) for _, p in pairs)
    z = (hits - exp) / math.sqrt(var) if var > 0 else 0.0
    return {
        "n": len(pairs),
        "rate": round(hits / len(pairs), 3),
        "expected": round(exp / len(pairs), 3),
        "z": round(z, 2),
        "p": round(0.5 * math.erfc(z / math.sqrt(2)), 3),
    }


def profit_ci(entries: list[dict[str, Any]]) -> dict[str, Any]:
    vals = [e["profit"] for e in entries if e["profit"] is not None]
    n = len(vals)
    if n < 2:
        return {"n": n}
    mean = sum(vals) / n
    sd = math.sqrt(sum((v - mean) ** 2 for v in vals) / (n - 1))
    se = sd / math.sqrt(n)
    z = mean / se if se > 0 else 0.0
    return {
        "mean": round(mean, 3),
        "ci95": [round(mean - 1.96 * se, 3), round(mean + 1.96 * se, 3)],
        "p_profit_gt_0": round(0.5 * math.erfc(z / math.sqrt(2)), 3),
    }


Cond = Callable[[Row], bool]


@dataclass(frozen=True)
class Variation:
    label: str
    cond: Cond
    market: str  # "any" (mais um gol até o fim) ou "team" (próximo gol do time)
    wait: int  # minutos que espera por preço depois da condição (0: só na foto)


def variations() -> list[Variation]:
    out: list[Variation] = []
    for t in (0.30, 0.50):
        for mk in ("any", "team"):
            out.append(Variation(f"chance clara {t:.2f}+ · {mk} · odd da foto", lambda r, t=t: r.chance >= t, mk, 0))
    for mk in ("any", "team"):
        out.append(
            Variation(f"chance clara 0.30+ · {mk} · odd em até {WAIT_PRICE} min", lambda r: r.chance >= 0.30, mk, 3)
        )
    rhythm: list[tuple[str, Cond]] = [
        ("xG 5' ≥ 0,30", lambda r: (r.xg5 or 0) >= 0.30),
        ("xG 5' ≥ 0,50", lambda r: (r.xg5 or 0) >= 0.50),
        ("xG 10' ≥ 0,50", lambda r: (r.xg10 or 0) >= 0.50),
        ("xG 10' ≥ 0,80", lambda r: (r.xg10 or 0) >= 0.80),
        ("xG 10' ≥ 1,20", lambda r: (r.xg10 or 0) >= 1.20),
        ("chances claras 10' ≥ 1", lambda r: r.ch10 >= 1),
        ("chances claras 10' ≥ 2", lambda r: r.ch10 >= 2),
        ("chances claras 15' ≥ 2", lambda r: r.ch15 >= 2),
    ]
    for name, cond in rhythm:
        for mk in ("any", "team"):
            out.append(Variation(f"ritmo {name} · {mk}", cond, mk, 0))
    return out


CONTROL = Variation("controle: sem condição, a cada 10 min", lambda r: True, "any", 0)


def entries_of(db: Session, rows_by_match: dict[int, list[Row]], v: Variation, cache: dict[Any, Any]) -> list[dict]:
    out: list[dict[str, Any]] = []
    for mid, rows in rows_by_match.items():
        last: dict[str, float] = {}
        armed: dict[str, float] = {}  # chance vista, esperando preço até o minuto corrido indicado
        for r in rows:  # em ordem de foto, mandante e visitante
            key = "match" if v.market == "any" else r.side
            if key in last and r.clock - last[key] < COOLDOWN:
                continue
            if v.cond(r) and key not in armed:
                armed[key] = r.clock + v.wait  # wait 0: só nesta foto
            if key not in armed:
                continue
            if r.clock > armed[key]:
                armed.pop(key)
                if not v.cond(r):
                    continue
                armed[key] = r.clock + v.wait
            m = r.mkt_any if v.market == "any" else r.mkt_team
            line, odd, fair = m
            if odd is None or fair is None:
                continue
            sk = (mid, r.at, v.market, r.side if v.market == "team" else None, line, odd)
            if sk not in cache:
                alert = AlertEvent(
                    rule_id=0,
                    match_id=mid,
                    at=r.at,
                    minute=r.minute,
                    home_goals=0,
                    away_goals=0,
                    message="",
                    side=r.side if v.market == "team" else None,
                    market="goals_limit_ft" if v.market == "any" else "next_goal_side",
                    line=line,
                    odd=odd,
                    fair=fair,
                )
                cache[sk] = alerts.settle(db, alert)
            last[key] = r.clock
            armed.pop(key, None)
            out.append({"match_id": mid, "minute": r.minute, "late": r.late, "odd": odd, "fair": fair,
                        "profit": cache[sk]})  # fmt: skip
    return out


def bands(rows: list[Row], name: str, get: Callable[[Row], float | None], cuts: list[float]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    edges = [*cuts, math.inf]
    for lo, hi in zip(edges, edges[1:], strict=False):
        sel = [r for r in rows if (v := get(r)) is not None and lo <= v < hi]
        label = f"{name} {lo:g}–{hi:g}" if hi != math.inf else f"{name} {lo:g}+"
        out[label] = {
            "rows": len(sel),
            "team10_vs_v2": rate(sel, "team10"),
            "any10_vs_v2": rate(sel, "any10"),
            "any_end_vs_casa": rate(sel, "any_end", "market"),
            "team_next_vs_casa": rate(sel, "team_next", "market"),
        }
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true", help="grava a exploração (+1 no N)")
    args = parser.parse_args()
    now = datetime.now(UTC)
    with Session(create_engine(get_settings().database_url.get_secret_value())) as db:
        matches = replay.finished_matches(db, SINCE, now - timedelta(hours=3))
        rows_by_match: dict[int, list[Row]] = {}
        info: Counter[str] = Counter()
        for gi, match in enumerate(matches, 1):
            rows, inf = match_rows(db, match)
            info.update(inf)
            if rows:
                rows_by_match[match.id] = rows
            db.expunge_all()
            if gi % 50 == 0:
                print(f"{gi}/{len(matches)} jogos", flush=True)
        all_rows = [r for rows in rows_by_match.values() for r in rows]
        ch = [r for r in all_rows if r.chance > 0]
        # Sem repetir: a primeira chance clara de cada jogo em cada 10 min (as seguidas se sobrepõem).
        dedup: list[Row] = []
        last_c: dict[int, float] = {}
        for r in ch:
            if r.match_id in last_c and r.clock - last_c[r.match_id] < COOLDOWN:
                continue
            last_c[r.match_id] = r.clock
            dedup.append(r)
        reaction = [r for r in ch if r.prev_any_fair is not None and r.mkt_any[2] is not None]
        reaction_team = [r for r in ch if r.prev_team_fair is not None and r.mkt_team[2] is not None]

        def chance_block(sel: list[Row]) -> dict[str, Any]:
            return {
                "n": len(sel),
                "jump_avg": round(sum(r.chance for r in sel) / len(sel), 3) if sel else None,
                **{f"{k}_vs_v2": rate(sel, k) for k in ("any5", "any10", "team5", "team10")},
                "any_end_vs_casa": rate(sel, "any_end", "market"),
                "team_next_vs_casa": rate(sel, "team_next", "market"),
                "any_end_vs_v2": rate(sel, "any_end"),
                "team_next_vs_v2": rate(sel, "team_next"),
                "market_state": dict(Counter(r.mkt_state for r in sel)),
                "team_market_missing": sum(1 for r in sel if r.mkt_state == "ok" and r.mkt_team[1] is None),
            }

        report: dict[str, Any] = {
            "games_total": len(matches),
            "info": dict(info),
            "games_used": len(rows_by_match),
            "games_discovery": sum(1 for rows in rows_by_match.values() if not rows[0].late),
            "rows": len(all_rows),
            "split": SPLIT.isoformat(),
            "chances": {
                "all": chance_block(ch),
                "dedup_10min": chance_block(dedup),
                "jump_0.50+": chance_block([r for r in ch if r.chance >= 0.5]),
                "discovery": chance_block([r for r in ch if not r.late]),
                "check": chance_block([r for r in ch if r.late]),
                "per_game": round(len(ch) / max(1, len(rows_by_match)), 2),
            },
            "market_reaction": {
                "n_any": len(reaction),
                "any_fair_before": round(sum(r.prev_any_fair or 0 for r in reaction) / max(1, len(reaction)), 3),
                "any_fair_at_chance": round(sum(r.mkt_any[2] or 0 for r in reaction) / max(1, len(reaction)), 3),
                "n_team": len(reaction_team),
                "team_fair_before": round(
                    sum(r.prev_team_fair or 0 for r in reaction_team) / max(1, len(reaction_team)), 3
                ),
                "team_fair_at_chance": round(
                    sum(r.mkt_team[2] or 0 for r in reaction_team) / max(1, len(reaction_team)), 3
                ),
                "v2_team_next_at_chance": round(
                    sum(r.model["team_next"] for r in reaction_team) / max(1, len(reaction_team)), 3
                ),
            },
            "baseline_all_rows": {
                **{f"{k}_vs_v2": rate(all_rows, k) for k in ("any5", "any10", "team5", "team10")},
                "any_end_vs_casa": rate(all_rows, "any_end", "market"),
                "team_next_vs_casa": rate(all_rows, "team_next", "market"),
                "market_state": dict(Counter(r.mkt_state for r in all_rows)),
            },
            "bands": {
                **bands(all_rows, "xG 5'", lambda r: r.xg5, [0, 0.1, 0.3, 0.5]),
                **bands(all_rows, "xG 10'", lambda r: r.xg10, [0, 0.2, 0.5, 0.8, 1.2]),
                **bands(all_rows, "chances 10'", lambda r: r.ch10, [0, 1, 2]),
                **bands(all_rows, "chances 15'", lambda r: r.ch15, [0, 1, 2]),
            },
            "variations": {},
        }
        cache: dict[Any, Any] = {}
        plan = variations()
        found: list[str] = []
        for v in [CONTROL, *plan]:
            es = entries_of(db, rows_by_match, v, cache)
            disc = [e for e in es if not e["late"]]
            chk = [e for e in es if e["late"]]
            item = {
                "market": "mais um gol no jogo" if v.market == "any" else "próximo gol do time",
                "all": metrics(es),
                "discovery": metrics(disc),
                "check": metrics(chk),
                "profit_all": profit_ci(es),
                "profit_check": profit_ci(chk),
            }
            d, c = item["discovery"], item["check"]
            passed = (
                v is not CONTROL
                and (d.get("n") or 0) >= 10
                and (c.get("n") or 0) >= 5
                and d["p"] < 0.05
                and c["p"] < 0.05
                and c["profit"] > 0
            )
            item["passed"] = passed
            if passed:
                found.append(v.label)
            report["variations"][v.label] = item
        report["variations_tested"] = len(plan)
        report["passed"] = found
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(json.dumps({k: v for k, v in report.items() if k not in ("bands", "variations")}, ensure_ascii=False,
                         indent=1))  # fmt: skip
        for name, b in report["bands"].items():
            print(name, json.dumps(b, ensure_ascii=False))
        for name, item in report["variations"].items():
            print(f"\n## {name} [{item['market']}] passou={item['passed']}")
            for part in ("all", "discovery", "check"):
                print(f"  {part}: {item[part]}")
            print(f"  lucro: {item['profit_all']} | conferência: {item['profit_check']}")

        if args.register:
            from intellisports.services.observation import protocol_hash

            user = db.scalars(select(User).order_by(User.created_at).limit(1)).one()
            study_slug = "explore_big_chances_v1"
            protocol = {
                "key": study_slug,
                "version": 1,
                "counts_in_n": True,
                "name": "Exploração do analista: chance clara (salto de xG) e ritmo de chances antes do gol",
                "hypothesis": (
                    "Depois de uma chance clara (xG do time +0,30 entre duas fotos sem gol) ou com ritmo alto de xG "
                    "e chances claras nos últimos 5–15 min, sai gol mais vezes do que a odd ao vivo do minuto prevê."
                ),
                "rule": (
                    f"{len(plan)} variações (chance clara 0,30+ e 0,50+ na odd da foto, 0,30+ com espera de "
                    f"{WAIT_PRICE} min pelo preço; xG 5' e 10' e chances claras 10' e 15' em cortes) sobre 'mais um "
                    "gol até o fim' e 'próximo gol do time', 1 unidade, 10 min entre entradas; jogos com fotos desde "
                    "25/11/2026. Não usa nada do estudo lacrado 0b11eba3."
                ),
                "criterion": (
                    "Descritivo: passou só se o acerto ficar acima da casa sem margem com p < 0,05 na descoberta "
                    "(25/11–11/12, 10+ entradas) e na conferência (12/12 em diante, 5+ entradas) e lucro > 0 na "
                    "conferência."
                ),
                "deadline": now.date().isoformat(),
            }
            cc = report["chances"]["all"]
            summary = (
                f"{len(found)} de {len(plan)} variações passaram: " + "; ".join(found)
                if found
                else (
                    f"Nenhuma das {len(plan)} variações acertou acima da odd nas duas partes. {cc['n']} chances "
                    f"claras: gol de alguém em 10 min {cc['any10_vs_v2'].get('rate')} contra "
                    f"{cc['any10_vs_v2'].get('expected')} do modelo v2; mais um gol até o fim "
                    f"{cc['any_end_vs_casa'].get('rate')} contra {cc['any_end_vs_casa'].get('expected')} da casa."
                )
            )
            if db.scalar(select(ProtocolRegistration).where(ProtocolRegistration.key == study_slug)) is None:
                db.add(
                    ProtocolRegistration(
                        user_id=user.id,
                        key=study_slug,
                        registered_at=now,
                        protocol=protocol,
                        protocol_hash=protocol_hash(protocol),
                        result={"final": {"verdict": "inconclusive" if found else "rejected", "summary": summary}},
                        finished_at=now,
                    )
                )
                db.commit()
            print("registro →", summary)


if __name__ == "__main__":
    main()
