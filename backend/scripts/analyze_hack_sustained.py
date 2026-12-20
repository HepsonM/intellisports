"""Analista, 5ª rodada (pedido do usuário, 20/12/2026): condições CONSTANTES nas regras Hack ativas.

"Pressão 70+. Todos precisam estar constantes por pelo menos 5 min (no máximo 4 ou 3); um minuto não decide." Para
cada regra Hack ativa (81, 87, 88, 89, 90, 91) mede, no replay dos jogos gravados desde 25/11/2026:

- a regra como está;
- variantes com as condições mantidas em CADA um dos últimos N minutos (N = 5, 4, 3): pressão do time em foco 70+,
  APPM próprio dos últimos 10 min 0,50+ e xG dos últimos 10 min 0,20+ ou 0,30+ (o resto da regra igual), e cada
  condição sozinha mantida, para ver qual corta mais.

Desfechos: (1) "gol OU escanteio" (qualquer time e só o time em foco) do disparo até o fim do tempo e nos 10 min
seguintes, contra a base da mesma janela e placar sem as condições, minuto a minuto (descritivo: não há mercado desse
evento); (2) o mercado-alvo da própria regra contra a casa sem margem (odd do minuto). Descoberta até 11/12,
conferência depois. Só dados até o minuto do disparo (APPM e xG de cada minuto só com fotos até aquele minuto).

Regras de escanteio (89–91): tipo de linha do asiático. Linha .5 é "limite" quando fica a +0,5 do total da casa
(total da casa = menor degrau da escada de 3 vias − 1); linha inteira ou de quarto é asiático de verdade. Mede também a
variante que só entra em linha inteira ou de quarto (espera dentro da janela, como a odd mínima), e a "hierarquia do
usuário" (limite a +0,5 da casa; senão asiático inteiro ou de quarto; o "+1" é linha inteira e cai no 2º nível), nas
regras de escanteio e no minuto em que as regras Over (81, 87, 88) disparam. "Contagem da casa" estimada = nossa
contagem final + (total da casa − nosso total no disparo): limite superior, porque parte da diferença é atraso nosso.

Exploração: soma 1 no N (`explore_hack_sustained_v1`).

    docker compose exec api-dev python scripts/analyze_hack_sustained.py [--register]
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).parent))
from analyze_hack_rules import SINCE, SPLIT, metrics, variant  # noqa: E402

from intellisports.config import get_settings  # noqa: E402
from intellisports.evaluation import settlement  # noqa: E402
from intellisports.models import AlertEvent, AlertRule, LiveSnapshot, ProtocolRegistration, User, as_utc  # noqa: E402
from intellisports.services import alerts, live_insights, odds_math, replay  # noqa: E402

RULES = (81, 87, 88, 89, 90, 91)
CORNER_RULES = (89, 90, 91)
OUT = Path("data/analysis/hack_sustained.json")
OFF = {
    "pressure_min": 0.0,
    "pressure_minutes": 1,
}
MINIMAL = {
    **OFF,
    "min_possession_total": 0.0,
    "min_appm_total": 0.0,
    "min_cg_total": 0,
    "recent_shots_on_or": 0,
    "recent_appm_or": 0.0,
    "min_corners_5": 0,
    "min_odd": None,
}


@dataclass(frozen=True)
class Spec:
    label: str
    config: alerts.RuleConfig
    n: int = 0  # minutos de constância de APPM/xG (0: não exige)
    appm: float = 0.0
    xg: float = 0.0
    asian_only: bool = False  # só linha inteira ou de quarto (regras de escanteio)
    hier: bool = False  # escolha do usuário: limite (+0,5 da casa), senão asiático inteiro/quarto, senão "+1"


def specs_for(rid: int, base: alerts.RuleConfig) -> list[Spec]:
    out = [Spec("atual", base)]
    for n in (5, 4, 3):
        p70 = variant(base, {"pressure_min": 70.0, "pressure_minutes": n})
        off = variant(base, OFF)
        out += [
            Spec(f"N{n} pressão 70", p70),
            Spec(f"N{n} pressão 70 + APPM 0,50", p70, n, 0.5),
            Spec(f"N{n} pressão 70 + APPM 0,50 + xG 0,20", p70, n, 0.5, 0.2),
            Spec(f"N{n} pressão 70 + APPM 0,50 + xG 0,30", p70, n, 0.5, 0.3),
            Spec(f"N{n} só APPM 0,50", off, n, 0.5),
            Spec(f"N{n} só xG 0,20", off, n, 0.0, 0.2),
        ]
    if rid in CORNER_RULES:
        out += [Spec(s.label + " · só linha inteira/quarto", s.config, s.n, s.appm, s.xg, True) for s in list(out)]
        best = next(s for s in out if s.label == "N3 pressão 70 + APPM 0,50")
        out += [
            Spec("atual · hierarquia do usuário", base, hier=True),
            Spec("N3 pressão 70 + APPM 0,50 · hierarquia do usuário", best.config, 3, 0.5, hier=True),
        ]
    return out


@dataclass(frozen=True)
class Pick:
    level: str  # "1 limite", "2 asiático" ou "2 asiático (+1)"
    line: float
    odd: float
    fair: float
    house: int  # total da casa (escada − 1; sem escada, a nossa contagem)
    ours: int


def corner_pick(market: Any, snap: LiveSnapshot, ht: bool) -> Pick | None:
    """Hierarquia do usuário para a entrada de escanteio: (1) limite = linha .5 a +0,5 do total da casa; (2) linha
    inteira ou de quarto acima do total; (3) "+1" (linha = total + 1, já incluída em 2). Só existe uma linha principal
    por foto, então é uma classificação da linha do minuto; linha .5 a +1,5 ou mais não entra."""
    if market is None:
        return None
    q = (market.markets or {}).get("corners_ht" if ht else "corners")
    if not q or q.get("line") is None or not q.get("over") or not q.get("under"):
        return None
    line, ours = float(q["line"]), corners(snap)
    known = house_total(market, ht)
    house = known if known is not None else ours
    fair = odds_math.fair_probabilities([q["over"], q["under"]])[0]
    if frac(line) == 0.5 and abs(line - house - 0.5) < 1e-9:
        level = "1 limite"
    elif frac(line) != 0.5 and line > house:
        # O "+1" (nível 3) é uma linha inteira: cai sempre no nível 2, marcado à parte.
        level = "2 asiático (+1)" if abs(line - house - 1) < 1e-9 else "2 asiático"
    else:
        return None
    return Pick(level, line, float(q["over"]), fair, house, ours)


def pick_profits(
    db: Session, match: Any, snaps: list[LiveSnapshot], at: datetime, pick: Pick, ht: bool
) -> tuple[float | None, float | None]:
    """(lucro pela nossa contagem, lucro pela contagem da casa estimada = nossa final + diferença no disparo)."""
    alert = AlertEvent(
        rule_id=0,
        match_id=match.id,
        at=at,
        minute=0,
        home_goals=0,
        away_goals=0,
        message="",
        side=None,
        market="corners_asian_main_ht" if ht else "corners_asian_main",
        line=pick.line,
        odd=pick.odd,
        fair=pick.fair,
    )
    ours = alerts.settle(db, alert)
    if ht:
        half = alerts.halftime_snapshot(snaps)
        final = corners(half) if half is not None else None
    else:
        final = alerts._final_corners(db, match, snaps)
    house = (
        None
        if final is None
        else settlement.profit("ou", pick.line, "over", pick.odd, final + pick.house - pick.ours, 0)
    )
    return ours, house


def frac(line: float) -> float:
    return round(line % 1, 2)


def house_total(market: Any, ht: bool) -> int | None:
    ladder = ((market.markets or {}) if market is not None else {}).get("corners_ht_ladder" if ht else "corners_ladder")
    keys = [int(float(k)) for k in (ladder or {})]
    return min(keys) - 1 if keys else None


def line_kind(line: float | None, house: int | None) -> str:
    if line is None:
        return "sem linha"
    if frac(line) in (0.0, 0.25, 0.75):
        return "inteira/quarto"
    if house is None:
        return ".5 sem escada"
    gap = line - house
    return ".5 limite (+0,5)" if gap < 1 else f".5 a +{gap:g}"


def corners(snap: LiveSnapshot, side: str | None = None) -> int:
    sides = (side,) if side else ("home", "away")
    return sum(int((snap.stats or {}).get(s, {}).get("corners", 0) or 0) for s in sides)


def goals(snap: LiveSnapshot, side: str | None = None) -> int:
    if side == "home":
        return snap.home_goals
    if side == "away":
        return snap.away_goals
    return snap.home_goals + snap.away_goals


def outcomes(snaps: list[LiveSnapshot], j: int, ht: bool, side: str | None) -> dict[str, bool] | None:
    """Gol ou escanteio depois da foto j (índice na lista completa): até o fim do tempo e nos 10 min seguintes."""
    cur = snaps[j]
    if ht:
        end = alerts.halftime_snapshot(snaps)
        if end is None:
            return None
        later = [s for s in snaps[j + 1 :] if s.status in ("1H", "HT") and s.captured_at <= end.captured_at]
    else:
        final = next((s for s in snaps if s.status in alerts.FINAL_STATUSES), None)
        if final is None:
            return None
        later = [s for s in snaps[j + 1 :] if s.status in ("2H", *alerts.FINAL_STATUSES)]
    soon = [s for s in later if s.minute <= cur.minute + 10]
    out: dict[str, bool] = {}
    for name, group in (("end", later), ("10", soon)):
        for who, sd in (("any", None), ("focus", side)):
            if who == "focus" and side is None:
                continue
            g = any(goals(s, sd) > goals(cur, sd) for s in group)
            c = any(corners(s, sd) > corners(cur, sd) for s in group)
            out[f"{who}_{name}"] = g or c
            out[f"{who}_{name}_goal"] = g
            out[f"{who}_{name}_corner"] = c
    return out


def recent_series(snaps: list[LiveSnapshot]) -> dict[str, list[tuple[float, float]]]:
    """APPM próprio e xG dos últimos 10 min de cada time em cada foto, só com as fotos até ela."""
    danger_ok = [False] * len(snaps)
    seen = False
    for i, s in enumerate(snaps):
        seen = seen or any("shots_in_box" in ((s.stats or {}).get(sd) or {}) for sd in ("home", "away"))
        danger_ok[i] = seen
    out: dict[str, list[tuple[float, float]]] = {"home": [], "away": []}
    for i, s in enumerate(snaps):
        prefix = snaps[: i + 1]
        for side in ("home", "away"):
            appm = (
                sum(alerts._window_sum(prefix, side, k, s.minute) for k in live_insights.DANGER_KEYS) / alerts.WINDOW
                if danger_ok[i]
                else -1.0
            )
            out[side].append((appm, alerts._window_sum(prefix, side, "xg", s.minute)))
    return out


def sustained(snaps: list[LiveSnapshot], series: list[tuple[float, float]], j: int, spec: Spec) -> bool:
    """APPM e xG acima do corte em cada um dos últimos N minutos (vale a foto mais recente de cada minuto, até j)."""
    minute = snaps[j].minute
    for m in range(minute - spec.n + 1, minute + 1):
        i = j
        while i >= 0 and snaps[i].minute > m:
            i -= 1
        if i < 0 or m - snaps[i].minute > 2:  # buraco na coleta: sem prova de constância
            return False
        appm, xg = series[i]
        if spec.appm and appm < spec.appm:
            return False
        if spec.xg and xg < spec.xg:
            return False
    return True


def rate(rows: list[dict[str, Any]], k: str) -> dict[str, Any]:
    vals = [r["out"][k] for r in rows if r["out"] is not None and k in r["out"]]
    if not vals:
        return {"n": 0}
    exp = [r["base"][k] for r in rows if r["out"] is not None and k in r["out"]]
    hits, e = sum(vals), sum(exp)
    var = sum(p * (1 - p) for p in exp)
    z = (hits - e) / math.sqrt(var) if var > 0 else 0.0
    return {
        "n": len(vals),
        "rate": round(hits / len(vals), 3),
        "base": round(e / len(vals), 3),
        "z": round(z, 2),
        "p": round(0.5 * math.erfc(z / math.sqrt(2)), 3),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true", help="grava a exploração (+1 no N)")
    args = parser.parse_args()
    now = datetime.now(UTC)
    with Session(create_engine(get_settings().database_url.get_secret_value())) as db:
        rules = {r.id: r for r in db.scalars(select(AlertRule).where(AlertRule.id.in_(RULES)))}
        bases = {rid: alerts.RuleConfig.model_validate(rules[rid].config) for rid in RULES}
        plan = [(rid, s) for rid in RULES for s in specs_for(rid, bases[rid])]
        minimal = {rid: variant(bases[rid], MINIMAL) for rid in RULES}
        by_side = [{sd: variant(s.config, {"pressure_side": sd}) for sd in ("home", "away")} for _, s in plan]
        mini_side = {r: {sd: variant(minimal[r], {"pressure_side": sd}) for sd in ("home", "away")} for r in RULES}
        cache: dict[tuple[Any, ...], float | None] = {}
        entries: list[list[dict[str, Any]]] = [[] for _ in plan]
        base_rows: dict[int, list[dict[str, Any]]] = defaultdict(list)  # (minuto, desfechos) sem as condições
        house_gap: Counter[tuple[str, int]] = Counter()  # total da casa − nossa contagem, nas janelas de canto
        lines_seen: Counter[tuple[str, str]] = Counter()  # tipo de linha no mercado, nas janelas das regras de canto
        matches = replay.finished_matches(db, SINCE, now)
        kickoff = {m.id: as_utc(m.kickoff_utc) for m in matches}
        for gi, match in enumerate(matches, 1):
            steps = replay.load_steps(db, match)
            if not steps:
                continue
            snaps = list(
                db.scalars(
                    select(LiveSnapshot)
                    .where(LiveSnapshot.match_id == match.id, LiveSnapshot.source == replay.SOURCE)
                    .order_by(LiveSnapshot.captured_at)
                )
            )
            index = {s.id: i for i, s in enumerate(snaps)}
            series = recent_series(snaps)
            favorite = None
            fired = [False] * len(plan)
            out_cache: dict[tuple[int, bool, str | None], dict[str, bool] | None] = {}

            def out_at(
                j: int,
                ht: bool,
                side: str | None,
                memo: dict[tuple[int, bool, str | None], dict[str, bool] | None] = out_cache,
                game: list[LiveSnapshot] = snaps,
            ) -> dict[str, bool] | None:
                if (j, ht, side) not in memo:
                    memo[(j, ht, side)] = outcomes(game, j, ht, side)
                return memo[(j, ht, side)]

            for step in steps:
                j = index[step.snap.id]
                # Base: todos os minutos da janela com o placar, aborto e expulsão da regra, sem as condições.
                for rid in RULES:
                    mini = minimal[rid]
                    if not mini.minute_from <= step.snap.minute <= mini.minute_to:
                        continue
                    ht = mini.target in alerts.HT_TARGETS
                    ok_sides = []
                    for side in ("home", "away"):
                        c = alerts.check(mini_side[rid][side], step.prefix, step.points, step.seen, step.possession)
                        if c.ok:
                            ok_sides.append(side)
                    if ok_sides:
                        any_out = out_at(j, ht, None)
                        for side in ok_sides:
                            focus = out_at(j, ht, side)
                            if any_out is not None and focus is not None:
                                base_rows[rid].append({"minute": step.snap.minute, "out": {**any_out, **focus}})
                    if rid in (89, 90) and step.market is not None:
                        q = (step.market.markets or {}).get("corners_ht" if ht else "corners")
                        if q and q.get("line") is not None:
                            house = house_total(step.market, ht)
                            if house is not None:
                                house_gap[("HT" if ht else "FT", house - corners(step.snap))] += 1
                            lines_seen[(rules[rid].name, line_kind(float(q["line"]), house))] += 1
                for pi, (rid, spec) in enumerate(plan):
                    config = spec.config
                    if fired[pi] or not config.minute_from <= step.snap.minute <= config.minute_to:
                        continue
                    ht = config.target in alerts.HT_TARGETS
                    for side in ("home", "away"):
                        c = alerts.check(
                            by_side[pi][side],
                            step.prefix,
                            step.points,
                            step.seen,
                            step.possession,
                            favorite,
                        )
                        if not c.ok or (spec.n and not sustained(snaps, series[side], j, spec)):
                            continue
                        pick = corner_pick(step.market, step.snap, ht) if spec.hier else None
                        if spec.hier:
                            if pick is None:
                                continue
                            line, odd, fair = pick.line, pick.odd, pick.fair
                        else:
                            line, odd, fair = alerts.market_at(
                                step.market, config.target, side, step.snap, config.race_n
                            )
                        if odd is None or not alerts.price_ok(
                            variant(config, {"min_odd": None}) if spec.hier else config, odd
                        ):
                            continue
                        if spec.asian_only and (line is None or frac(line) == 0.5):
                            continue
                        alert = AlertEvent(
                            rule_id=0,
                            match_id=match.id,
                            at=step.at,
                            minute=step.snap.minute,
                            home_goals=step.snap.home_goals,
                            away_goals=step.snap.away_goals,
                            message="",
                            side=side,
                            market=config.target,
                            line=line,
                            odd=odd,
                            fair=fair,
                        )
                        sk = (match.id, step.at, side, config.target, line, odd)
                        if sk not in cache:
                            cache[sk] = alerts.settle(db, alert)
                        any_out, focus = out_at(j, ht, None), out_at(j, ht, side)
                        house = house_total(step.market, ht) if rid in CORNER_RULES else None
                        extra: dict[str, Any] = {}
                        if spec.hier and pick is not None:
                            extra = {
                                "level": pick.level,
                                "profit_house": pick_profits(db, match, snaps, step.at, pick, ht)[1],
                            }
                        if rid in (81, 87, 88) and spec.label in ("atual", "N3 pressão 70 + APPM 0,50"):
                            after = corner_pick(step.market, step.snap, ht)
                            if after is not None:
                                po, ph = pick_profits(db, match, snaps, step.at, after, ht)
                                extra["corner_after"] = {
                                    "level": after.level,
                                    "odd": after.odd,
                                    "fair": after.fair,
                                    "profit": po,
                                    "profit_house": ph,
                                }
                        entries[pi].append(
                            {
                                "match_id": match.id,
                                "minute": step.snap.minute,
                                "side": side,
                                "line": line,
                                "odd": odd,
                                "fair": fair,
                                "profit": cache[sk],
                                "our_corners": corners(step.snap) if rid in CORNER_RULES else None,
                                "house_total": house,
                                "kind": line_kind(line, house) if rid in CORNER_RULES else None,
                                "out": {**any_out, **focus} if any_out is not None and focus is not None else None,
                                **extra,
                            }
                        )
                        fired[pi] = True
                        break
            db.expunge_all()
            if gi % 100 == 0:
                print(f"{gi}/{len(matches)} jogos", flush=True)

        # Base por minuto (para comparar cada disparo com os minutos iguais da mesma janela).
        keys = [f"{w}_{t}{s}" for w in ("any", "focus") for t in ("end", "10") for s in ("", "_goal", "_corner")]
        base_by_minute: dict[int, dict[int, dict[str, float]]] = {}
        base_summary: dict[str, Any] = {}
        for rid, rows in base_rows.items():
            by: dict[int, list[dict[str, bool]]] = defaultdict(list)
            for r in rows:
                by[r["minute"]].append(r["out"])
            base_by_minute[rid] = {m: {k: sum(o[k] for o in os) / len(os) for k in keys} for m, os in by.items()}
            base_summary[str(rid)] = {
                "rows": len(rows),
                **{k: round(sum(r["out"][k] for r in rows) / len(rows), 3) for k in keys},
            }

        days_disc = (SPLIT - SINCE).days
        days_chk = max(1.0, (now - SPLIT).total_seconds() / 86400 - 1)  # jogos encerrados até ontem
        report: dict[str, Any] = {
            "games": len(matches),
            "games_discovery": sum(1 for k in kickoff.values() if k < SPLIT),
            "base": base_summary,
            "house_gap": {f"{a} {b:+d}": v for (a, b), v in sorted(house_gap.items())},
            "lines_seen": {f"{a} · {b}": v for (a, b), v in sorted(lines_seen.items())},
            "rules": {},
        }
        report["games_check"] = report["games"] - report["games_discovery"]
        # Tipo de linha do asiático de escanteios em todas as odds ao vivo do período (jogo e 1º tempo).
        for mk in ("corners", "corners_ht"):
            rows_sql = db.execute(
                text(
                    "select round(((markets::jsonb->:mk->>'line')::numeric % 1), 2) f, count(*) from live_odds "
                    "where captured_at >= :since and markets::jsonb->:mk->>'line' is not null group by 1"
                ),
                {"mk": mk, "since": SINCE},
            ).all()
            report[f"all_odds_{mk}"] = {str(f): c for f, c in rows_sql}
        for (rid, spec), rows in zip(plan, entries, strict=True):
            for r in rows:
                r["base"] = base_by_minute.get(rid, {}).get(r["minute"]) or {k: 0.0 for k in keys}
            disc = [r for r in rows if kickoff[r["match_id"]] < SPLIT]
            chk = [r for r in rows if kickoff[r["match_id"]] >= SPLIT]
            item = {
                "label": spec.label,
                "fires": len(rows),
                "per_day_disc": round(len(disc) / days_disc, 2),
                "per_day_check": round(len(chk) / days_chk, 2),
                "event": {k: rate(rows, k) for k in keys},
                "event_check": {k: rate(chk, k) for k in ("any_end", "focus_end", "any_10", "focus_10")},
                "market": {"all": metrics(rows), "discovery": metrics(disc), "check": metrics(chk)},
            }
            if spec.hier:
                item["levels"] = {
                    lv: {
                        "all": metrics([r for r in rows if r["level"] == lv]),
                        "discovery": metrics([r for r in disc if r["level"] == lv]),
                        "check": metrics([r for r in chk if r["level"] == lv]),
                        "house_count": metrics([{**r, "profit": r["profit_house"]} for r in rows if r["level"] == lv]),
                    }
                    for lv in sorted({r["level"] for r in rows})
                }
                item["house_count_all"] = metrics([{**r, "profit": r["profit_house"]} for r in rows])
            if any("corner_after" in r for r in rows):
                ca = [
                    {**r["corner_after"], "match_id": r["match_id"], "late": kickoff[r["match_id"]] >= SPLIT}
                    for r in rows
                    if "corner_after" in r
                ]
                item["corner_after"] = {
                    "with_market": len(ca),
                    "levels": dict(Counter(x["level"] for x in ca)),
                    "all": metrics(ca),
                    "discovery": metrics([x for x in ca if not x["late"]]),
                    "check": metrics([x for x in ca if x["late"]]),
                    "house_count": metrics([{**x, "profit": x["profit_house"]} for x in ca]),
                    **{
                        f"level {lv}": metrics([x for x in ca if x["level"] == lv])
                        for lv in sorted({x["level"] for x in ca})
                    },
                }
            if rid in CORNER_RULES:
                item["kinds"] = dict(Counter(r["kind"] for r in rows))
                item["kinds_hits"] = {
                    k: metrics([r for r in rows if r["kind"] == k]) for k in {r["kind"] for r in rows}
                }
            report["rules"].setdefault(f"{rid} {rules[rid].name}", []).append(item)
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(f"{len(plan)} variações em {len(matches)} jogos → {OUT}")

        if args.register:
            from intellisports.services.observation import protocol_hash

            user = db.scalars(select(User).order_by(User.created_at).limit(1)).one()
            study_slug = "explore_hack_sustained_v1"
            found = [
                (name, it["label"])
                for name, items in report["rules"].items()
                for it in items
                if it["label"] != "atual"
                and (it["market"]["discovery"].get("n") or 0) >= 10
                and (it["market"]["check"].get("n") or 0) >= 5
                and it["market"]["discovery"]["p"] < 0.05
                and it["market"]["check"]["excess"] > 0
            ]
            protocol = {
                "key": study_slug,
                "version": 1,
                "counts_in_n": True,
                "name": "Exploração do analista (5ª rodada): condições constantes nas regras Hack",
                "hypothesis": (
                    "Pressão 70+, APPM próprio 0,50+ e xG recente mantidos por 3 a 5 minutos acertam mais do que a "
                    "odd do minuto e fazem sair mais gol ou escanteio do que a base da janela."
                ),
                "rule": (
                    f"{len(plan)} variações no replay das regras 81, 87, 88, 89, 90 e 91 (constância N = 5, 4, 3; xG "
                    "0,20 e 0,30; cada condição sozinha; nas de escanteio, só linha inteira ou de quarto), em todos os "
                    "jogos com fotos desde 25/11/2026."
                ),
                "criterion": (
                    "Descritivo: achado só se p < 0,05 na descoberta (25/11–11/12, 10+ entradas) e sobra positiva "
                    "na conferência (12/12 em diante, 5+ entradas)."
                ),
                "deadline": now.date().isoformat(),
            }
            summary = (
                f"{len(found)} de {len(plan)} variações acima da odd nas duas partes: "
                + "; ".join(f"{a}: {b}" for a, b in found[:3])
                if found
                else f"Nenhuma das {len(plan)} variações acertou acima da odd nas duas partes."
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
