"""Analista, 4ª rodada (pedido do usuário, 19/12/2026): o time do Hack chegar a N escanteios no 2º tempo.

O usuário aposta "o time marcar 7 (ou 9) escanteios" no 2º tempo, escolhendo pela odd (~2,00, ou 4,00+ no mais alto).
Ao vivo, a fonte não traz "escanteios do time mais/menos"; traz a "corrida aos N escanteios" (Race to the Nth corner:
time 1, time 2 ou nenhum), que é a mesma aposta quando o adversário está longe de N. Para cada jogo, na 1ª foto da
janela em que o time em foco cumpre as condições, escolhe o N cuja odd do time em foco cai na faixa (a mais perto do
alvo) e mede contra a casa sem margem (3 vias) e o lucro, na descoberta (25/11–11/12) e na conferência (12/12 on).
Os dois chegando na mesma foto = devolvida. Exploração: +1 no N (`explore_corner_race_2h_v1`).

    docker compose exec api-dev python scripts/analyze_corner_race_round4.py [--register]
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).parent))
from analyze_corners_round3 import BASE_UPDATE, summarize  # noqa: E402
from analyze_hack_rules import SINCE, SPLIT  # noqa: E402

from intellisports.config import get_settings  # noqa: E402
from intellisports.models import AlertRule, LiveSnapshot, ProtocolRegistration, User, as_utc  # noqa: E402
from intellisports.services import alerts, replay  # noqa: E402

OUT = Path("data/analysis/corner_race_round4.json")
WINDOWS = [(46, 55), (56, 65), (66, 75)]
CONDITIONS: dict[str, dict[str, Any]] = {
    "só placar": {},
    "pico 70": {"pressure_min": 70.0},
    "1+ escanteio do time em 5 min": {"min_corners_5": 1},
    "pressão 50/3": {"pressure_min": 50.0, "pressure_minutes": 3},
    "APPM10 0,5": {"min_appm_10": 0.5},
}
BANDS = {"odd ~2 (1,80–2,60)": (1.8, 2.6, 2.0), "odd ~4 (3,50–6,00)": (3.5, 6.0, 4.0)}


def pick(step: Any, side: str, band: tuple[float, float, float]) -> tuple[int, float, float] | None:
    """(N, odd do time, chance sem margem) da corrida com a odd do time mais perto do alvo, dentro da faixa."""
    races = ((step.market.markets or {}) if step.market is not None else {}).get("corner_race") or {}
    mine = int((step.snap.stats.get(side) or {}).get("corners", 0) or 0)
    best = None
    for n_text, q in races.items():
        n = int(n_text)
        if n <= mine or not {"home", "away", "neither"} <= set(q):
            continue
        odd = float(q[side])
        if not band[0] <= odd <= band[1]:
            continue
        inv = {k: 1 / float(q[k]) for k in ("home", "away", "neither")}
        fair = inv[side] / sum(inv.values())
        if best is None or abs(odd - band[2]) < abs(best[1] - band[2]):
            best = (n, odd, fair)
    return best


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true")
    args = parser.parse_args()
    now = datetime.now(UTC)
    with Session(create_engine(get_settings().database_url.get_secret_value())) as db:
        base = alerts.RuleConfig.model_validate(db.get(AlertRule, 83).config)  # type: ignore[union-attr]
        plan: list[tuple[str, alerts.RuleConfig]] = []
        for a, b in WINDOWS:
            for cname, cond in CONDITIONS.items():
                update = {**BASE_UPDATE, **cond, "minute_from": a, "minute_to": b, "no_goal_from": None}
                update |= {"no_goal_to": None, "target": "goals_limit_ft"}
                plan.append((f"{a}'–{b}' · {cname}", alerts.RuleConfig.model_validate({**base.model_dump(), **update})))
        rows: dict[str, list[dict[str, Any]]] = {f"{label} · {band}": [] for label, _ in plan for band in BANDS}
        matches = replay.finished_matches(db, SINCE, now)
        kickoff = {m.id: as_utc(m.kickoff_utc) for m in matches}
        for i, match in enumerate(matches, 1):
            steps = [s for s in replay.load_steps(db, match) if s.snap.status == "2H"]
            if not steps:
                continue
            snaps = list(
                db.scalars(
                    select(LiveSnapshot)
                    .where(LiveSnapshot.match_id == match.id, LiveSnapshot.source == replay.SOURCE)
                    .order_by(LiveSnapshot.captured_at)
                )
            )
            if snaps[-1].status not in ("FT", "AET", "PEN"):
                continue
            for label, config in plan:
                for band_name, band in BANDS.items():
                    for step in steps:
                        check = alerts.check(config, step.prefix, step.points, step.seen, step.possession, None)
                        if not check.ok or check.side not in ("home", "away"):
                            continue
                        chosen = pick(step, check.side, band)
                        if chosen is None:
                            continue
                        n, odd, fair = chosen
                        later = [s for s in snaps if as_utc(s.captured_at) > step.at]
                        winner = alerts.race_winner(later, n)
                        profit = 0.0 if winner == "both" else odd - 1 if winner == check.side else -1.0
                        entry = {"odd": odd, "fair": fair, "profit": profit, "win": profit > 0, "push": profit == 0}
                        rows[f"{label} · {band_name}"].append(
                            {"race": entry, "match_id": match.id, "minute": step.snap.minute, "n": n}
                        )
                        break
            db.expunge_all()
            if i % 100 == 0:
                print(f"{i}/{len(matches)} jogos", flush=True)
        report: dict[str, dict[str, Any]] = {
            label: {
                "all": summarize(items, "race"),
                "discovery": summarize([r for r in items if kickoff[r["match_id"]] < SPLIT], "race"),
                "check": summarize([r for r in items if kickoff[r["match_id"]] >= SPLIT], "race"),
                "n_values": sorted({r["n"] for r in items}),
            }
            for label, items in rows.items()
        }
        OUT.write_text(json.dumps({"games": len(matches), "rules": report}, ensure_ascii=False, indent=1), "utf-8")
        print(f"{len(report)} variações em {len(matches)} jogos → {OUT}")
        found = [
            label
            for label, r in report.items()
            if (r["discovery"].get("n") or 0) >= 10
            and (r["check"].get("n") or 0) >= 5
            and r["discovery"]["p"] < 0.05
            and (r["check"].get("excess") or 0) > 0
        ]
        summary = (
            f"{len(found)} de {len(report)} variações acima da odd nas duas partes: " + "; ".join(found[:3])
            if found
            else f"Nenhuma das {len(report)} variações acertou acima da odd nas duas partes."
        )
        print(summary)
        if args.register:
            from intellisports.services.observation import protocol_hash

            user = db.scalars(select(User).order_by(User.created_at).limit(1)).one()
            study_slug = "explore_corner_race_2h_v1"
            protocol = {
                "key": study_slug,
                "version": 1,
                "counts_in_n": True,
                "name": "Exploração do analista (4ª rodada): time do Hack chegar a N escanteios no 2º tempo",
                "hypothesis": "No 2º tempo, a corrida aos N escanteios do time em foco (N escolhido pela odd ~2 ou "
                "~4) acerta mais do que a casa prevê.",
                "rule": f"{len(report)} variações (3 janelas × 5 condições × 2 faixas de odd) no replay desde "
                "25/11/2026.",
                "criterion": "Descritivo: achado só se p < 0,05 na descoberta (10+ entradas) e sobra positiva na "
                "conferência (5+ entradas).",
                "deadline": now.date().isoformat(),
            }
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


if __name__ == "__main__":
    main()
