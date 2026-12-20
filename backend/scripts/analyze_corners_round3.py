"""Analista, 3ª rodada (pedido do usuário, 19/12/2026): escanteios depois do Hack, no jeito que o usuário opera.

Depois do sinal do Hack (time em foco empatando ou perdendo por 1, sem um a menos), sem gol na janela, mede no replay
de cada jogo, à odd do minuto, quatro pernas e dois pacotes:

- gol: "mais um gol" até o intervalo ou o fim (Over limite);
- escanteio limite (o "+4,5 com 4 no jogo"): a fonte não traz essa linha como mercado de 2 vias; ela vem da escada de 3
  vias da casa (Exatamente N+1 + Mais de N+1), apostando nas duas proporcionalmente. Só quando a escada começa no nosso
  total + 1 (a contagem da casa igual à nossa): sem isso, é o defeito da 1ª rodada;
- escanteio "mais de N+1" da escada (precisa de 2 ou mais; odd alta);
- asiático de escanteios na linha principal da casa (com devolução nas linhas inteiras);
- pacote gol + limite (1 unidade em cada) e "zoião" (múltipla gol × limite, odd = produto: a fonte não traz a múltipla
  do mesmo jogo, e o produto supõe independência).

Medida: sobra de acerto contra a casa sem margem e lucro, na descoberta (25/11–11/12) e na conferência (12/12 on).
Exploração: +2 no N (`explore_corners_after_hack_ht_v1` e `_ft_v1`).

    docker compose exec api-dev python scripts/analyze_corners_round3.py [--register]
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).parent))
from analyze_hack_rules import SINCE, SPLIT  # noqa: E402

from intellisports.config import get_settings  # noqa: E402
from intellisports.models import AlertEvent, AlertRule, LiveSnapshot, ProtocolRegistration, User, as_utc  # noqa: E402
from intellisports.services import alerts, api_football, replay  # noqa: E402

OUT = Path("data/analysis/corners_round3.json")
PERIODS: dict[str, dict[str, Any]] = {
    "ht": {"base": 81, "windows": [(36, 39), (40, 43)], "goal": "goals_limit_ht", "ladder": "corners_ht_ladder"},
    "ft": {"base": 83, "windows": [(80, 84), (85, 88)], "goal": "goals_limit_ft", "ladder": "corners_ladder"},
}
PERIODS["ht"]["asian"] = "corners_ht"
PERIODS["ft"]["asian"] = "corners"
BASE_UPDATE = {
    "min_possession_total": 0.0,
    "min_appm_total": 0.0,
    "min_cg_total": 0,
    "recent_shots_on_or": 0,
    "recent_appm_or": 0.0,
    "min_corners_5": 0,
    "min_appm_10": 0.0,
    "pressure_side": "either",
    "pressure_min": 0.0,
    "pressure_minutes": 1,
    "focus_score": "level_or_behind_1",
    "red_card": "focus_not_down",
    "min_odd": None,
    "cooldown_minutes": 120,
}
CONDITIONS: dict[str, dict[str, Any]] = {
    "só placar": {},
    "pico 60": {"pressure_min": 60.0},
    "pico 70": {"pressure_min": 70.0},
    "1+ escanteio do time em 5 min": {"min_corners_5": 1},
    "2+ escanteios do time em 5 min": {"min_corners_5": 2},
    "APPM10 0,5": {"min_appm_10": 0.5},
}
LEGS = ("gol", "limite", "over_n1", "asiático", "pacote", "zoião")


def corners(snap: Any) -> int:
    st = snap.stats or {}
    return int(((st.get("home") or {}).get("corners") or 0) + ((st.get("away") or {}).get("corners") or 0))


def asian_over(line: float, odd: float, final: int) -> float:
    """Lucro de 1 unidade no "mais" asiático (linhas de quarto viram duas meias apostas)."""
    if abs(line * 2 - round(line * 2)) > 1e-9:
        return (asian_over(line - 0.25, odd, final) + asian_over(line + 0.25, odd, final)) / 2
    if final > line:
        return odd - 1
    if final == line:
        return 0.0
    return -1.0


def final_count(snaps: list[Any], period: str) -> int | None:
    if period == "ht":
        half = alerts.halftime_snapshot(snaps)
        return corners(half) if half is not None else None
    last = snaps[-1] if snaps else None
    return corners(last) if last is not None and last.status in api_football.FINISHED else None


def legs_at(db: Session, step: Any, match: Any, side: str, period: dict[str, Any], final: int) -> dict[str, Any]:
    snap, mk = step.snap, (step.market.markets or {}) if step.market is not None else {}
    out: dict[str, Any] = {}
    line, odd, fair = alerts.market_at(step.market, period["goal"], side, snap)
    if odd is not None and fair is not None:
        alert = AlertEvent(rule_id=0, match_id=match.id, at=step.at, minute=snap.minute, home_goals=snap.home_goals,
                           away_goals=snap.away_goals, message="", side=side, market=period["goal"], line=line,
                           odd=odd, fair=fair)  # fmt: skip
        profit = alerts.settle(db, alert)
        if profit is not None:
            out["gol"] = {"odd": odd, "fair": fair, "profit": profit, "win": profit > 0}
    c = corners(snap)
    q = (mk.get(period["ladder"]) or {}).get(f"{c + 1:g}")
    if q and {"over", "exactly", "under"} <= set(q) and min(float(k) for k in mk[period["ladder"]]) == c + 1:
        inv = {k: 1 / q[k] for k in ("over", "exactly", "under")}
        total = sum(inv.values())
        synthetic = 1 / (inv["over"] + inv["exactly"])
        hit = final >= c + 1
        out["limite"] = {"odd": synthetic, "fair": (inv["over"] + inv["exactly"]) / total,
                         "profit": synthetic - 1 if hit else -1.0, "win": hit}  # fmt: skip
        big = final > c + 1
        out["over_n1"] = {"odd": q["over"], "fair": inv["over"] / total,
                          "profit": q["over"] - 1 if big else -1.0, "win": big}  # fmt: skip
    a = mk.get(period["asian"])
    if a and a.get("over") and a.get("under") and a.get("line") is not None:
        p = asian_over(float(a["line"]), float(a["over"]), final)
        fair_a = (1 / a["over"]) / (1 / a["over"] + 1 / a["under"])
        out["asiático"] = {"odd": a["over"], "fair": fair_a, "profit": p, "win": p > 0, "push": p == 0,
                           "line_minus_total": float(a["line"]) - c}  # fmt: skip
    if "gol" in out and "limite" in out:
        g, lim = out["gol"], out["limite"]
        out["pacote"] = {"profit": g["profit"] + lim["profit"], "stake": 2}
        both = g["win"] and lim["win"]
        odd2 = g["odd"] * lim["odd"]
        out["zoião"] = {"odd": odd2, "fair": g["fair"] * lim["fair"], "profit": odd2 - 1 if both else -1.0, "win": both}
    return out


def summarize(rows: list[dict[str, Any]], leg: str) -> dict[str, Any]:
    items = [r[leg] for r in rows if leg in r]
    if not items:
        return {"n": 0}
    n = len(items)
    profit = sum(x["profit"] for x in items)
    if leg == "pacote":
        return {"n": n, "profit": round(profit, 2), "roi": round(profit / (2 * n), 3)}
    decided = [x for x in items if not x.get("push")]
    hits = sum(1 for x in decided if x["win"])
    exp = sum(x["fair"] for x in decided)
    var = sum(x["fair"] * (1 - x["fair"]) for x in decided)
    z = (hits - exp) / math.sqrt(var) if var > 0 else 0.0
    return {
        "n": n,
        "hit_rate": round(hits / len(decided), 3) if decided else None,
        "market": round(exp / len(decided), 3) if decided else None,
        "excess": round((hits - exp) / len(decided), 3) if decided else None,
        "p": round(0.5 * math.erfc(z / math.sqrt(2)), 3),
        "profit": round(profit, 2),
        "roi": round(profit / n, 3),
        "avg_odd": round(sum(x["odd"] for x in items) / n, 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true")
    args = parser.parse_args()
    now = datetime.now(UTC)
    with Session(create_engine(get_settings().database_url.get_secret_value())) as db:
        plan: list[tuple[str, str, alerts.RuleConfig]] = []
        for key, period in PERIODS.items():
            base = alerts.RuleConfig.model_validate(db.get(AlertRule, period["base"]).config)  # type: ignore[union-attr]
            for a, b in period["windows"]:
                for cname, cond in CONDITIONS.items():
                    update = {**BASE_UPDATE, **cond, "minute_from": a, "minute_to": b}
                    # Sem gol na janela do Hack (22'–35' ou 78'–82') nem na de escanteio antes da entrada.
                    update |= {"no_goal_from": 22 if key == "ht" else 78, "no_goal_to": b}
                    plan.append(
                        (key, f"{a}'–{b}' · {cname}", alerts.RuleConfig.model_validate({**base.model_dump(), **update}))
                    )
        found: list[list[dict[str, Any]]] = [[] for _ in plan]
        matches = replay.finished_matches(db, SINCE, now)
        kickoff = {m.id: as_utc(m.kickoff_utc) for m in matches}
        for i, match in enumerate(matches, 1):
            steps = replay.load_steps(db, match)
            if not steps:
                continue
            snaps = list(db.scalars(select(LiveSnapshot).where(LiveSnapshot.match_id == match.id,
                                                               LiveSnapshot.source == replay.SOURCE)
                                    .order_by(LiveSnapshot.captured_at)))  # fmt: skip
            finals = {"ht": final_count(snaps, "ht"), "ft": final_count(snaps, "ft")}
            for (key, _, config), out in zip(plan, found, strict=True):
                final = finals[key]
                if final is None:
                    continue
                for step in steps:
                    check = alerts.check(config, step.prefix, step.points, step.seen, step.possession, None)
                    if not check.ok or check.side is None:
                        continue
                    legs = legs_at(db, step, match, check.side, PERIODS[key], final)
                    if "gol" not in legs:
                        continue  # sem preço do gol, espera o minuto seguinte (como a regra ao vivo)
                    legs["match_id"] = match.id
                    legs["minute"] = step.snap.minute
                    out.append(legs)
                    break
            db.expunge_all()
            if i % 100 == 0:
                print(f"{i}/{len(matches)} jogos", flush=True)
        report: dict[str, Any] = {"games": len(matches), "rules": {}}
        for (key, label, _), rows in zip(plan, found, strict=True):
            disc = [r for r in rows if kickoff[r["match_id"]] < SPLIT]
            chk = [r for r in rows if kickoff[r["match_id"]] >= SPLIT]
            report["rules"].setdefault(key, []).append(
                {
                    "label": label,
                    "legs": {
                        leg: {
                            "all": summarize(rows, leg),
                            "discovery": summarize(disc, leg),
                            "check": summarize(chk, leg),
                        }
                        for leg in LEGS
                    },
                    "asian_lines": sorted({r["asiático"]["line_minus_total"] for r in rows if "asiático" in r}),
                }  # fmt: skip
            )
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1), "utf-8")
        print(f"{len(plan)} variações em {len(matches)} jogos → {OUT}")
        if args.register:
            from intellisports.services.observation import protocol_hash

            user = db.scalars(select(User).order_by(User.created_at).limit(1)).one()
            for key, items in report["rules"].items():
                hits = [
                    f"{r['label']} · {leg}"
                    for r in items
                    for leg in ("limite", "over_n1", "asiático", "zoião")
                    if (r["legs"][leg]["discovery"].get("n") or 0) >= 10
                    and (r["legs"][leg]["check"].get("n") or 0) >= 5
                    and r["legs"][leg]["discovery"]["p"] < 0.05
                    and (r["legs"][leg]["check"].get("excess") or 0) > 0
                ]
                rkey = f"explore_corners_after_hack_{key}_v1"
                protocol = {
                    "key": rkey,
                    "version": 1,
                    "counts_in_n": True,
                    "name": f"Exploração do analista (3ª rodada): escanteios depois do Hack ({key.upper()})",
                    "hypothesis": "Depois do sinal do Hack sem gol, o escanteio (limite, asiático, N+1) ou o pacote "
                    "gol + escanteio acerta mais do que a odd do minuto.",
                    "rule": f"{len(items)} variações × 4 pernas e 2 pacotes no replay desde 25/11/2026.",
                    "criterion": "Descritivo: achado só se p < 0,05 na descoberta (10+ entradas) e sobra positiva na "
                    "conferência (5+ entradas).",
                    "deadline": now.date().isoformat(),
                }
                summary = (
                    f"{len(hits)} combinação(ões) acima da odd nas duas partes: " + "; ".join(hits[:3])
                    if hits
                    else "Nenhuma perna de escanteio nem pacote acertou acima da odd nas duas partes."
                )
                if db.scalar(select(ProtocolRegistration).where(ProtocolRegistration.key == rkey)) is None:
                    db.add(
                        ProtocolRegistration(
                            user_id=user.id,
                            key=rkey,
                            registered_at=now,
                            protocol=protocol,
                            protocol_hash=protocol_hash(protocol),
                            result={"final": {"verdict": "inconclusive" if hits else "rejected", "summary": summary}},
                            finished_at=now,
                        )
                    )
                print(key, "→", summary)
            db.commit()


if __name__ == "__main__":
    main()
