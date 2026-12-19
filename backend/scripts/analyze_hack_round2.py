"""Analista, 2ª rodada (pedido do usuário, 19/12/2026): Over FT mais tarde (70' em diante) e Over HT com pressão maior,
sem posse, com APPM dos últimos 10 minutos. Mesma medida e mesma divisão da 1ª rodada (`analyze_hack_rules.py`).
Exploração: soma 2 no N (`explore_hack_v2_over_ft_late_v1` e `explore_hack_v2_over_ht_pressure_v1`).

    docker compose exec api-dev python scripts/analyze_hack_round2.py [--register]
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
from analyze_hack_rules import SINCE, SPLIT, metrics, variant  # noqa: E402

from intellisports.config import get_settings  # noqa: E402
from intellisports.models import AlertRule, ProtocolRegistration, User, as_utc  # noqa: E402
from intellisports.services import alerts, replay  # noqa: E402

OUT = Path("data/analysis/hack_v2_round2.json")
NO_FILTERS = {
    "min_possession_total": 0.0,
    "min_appm_total": 0.0,
    "min_cg_total": 0,
    "recent_shots_on_or": 0,
    "recent_appm_or": 0.0,
    "min_corners_5": 0,
}
PRESSURE = {"sem pressão": {"pressure_min": 0.0}, "pressão 50/3": {"pressure_min": 50.0, "pressure_minutes": 3}}
PRESSURE |= {f"pico {v:g}": {"pressure_min": v, "pressure_minutes": 1} for v in (60.0, 70.0, 80.0)}
APPM = {"sem APPM": {"min_appm_10": 0.0}, "APPM10 0,5": {"min_appm_10": 0.5}, "APPM10 0,7": {"min_appm_10": 0.7}}


def plan_for(base: alerts.RuleConfig, family: str) -> list[tuple[str, alerts.RuleConfig]]:
    out = []
    if family == "over_ft_late":
        windows = [(70, 74), (75, 79), (78, 82), (80, 84), (83, 87)]
        odds: dict[str, float | None] = {"sem odd mínima": None, "odd 1,50+": 1.5, "odd 1,70+": 1.7}
    else:
        windows = [(22, 29), (22, 35)]
        odds = {"odd 1,70+": 1.7}
    for a, b in windows:
        for pname, p in PRESSURE.items():
            for aname, ap in APPM.items():
                for oname, odd in odds.items():
                    update = {**NO_FILTERS, **p, **ap, "minute_from": a, "minute_to": b, "min_odd": odd}
                    update |= {"no_goal_from": a, "no_goal_to": b}
                    out.append((f"{a}'–{b}' · {pname} · {aname} · {oname}", variant(base, update)))
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true")
    args = parser.parse_args()
    now = datetime.now(UTC)
    with Session(create_engine(get_settings().database_url.get_secret_value())) as db:
        ft = alerts.RuleConfig.model_validate(db.get(AlertRule, 83).config)  # type: ignore[union-attr]
        ht = alerts.RuleConfig.model_validate(db.get(AlertRule, 81).config)  # type: ignore[union-attr]
        plan = [("over_ft_late", *x) for x in plan_for(ft, "over_ft_late")]
        plan += [("over_ht_pressure", *x) for x in plan_for(ht, "over_ht_pressure")]
        cache: dict[tuple[Any, ...], float | None] = {}
        settle = alerts.settle

        def cached_settle(session: Session, alert: Any) -> float | None:
            key = (alert.match_id, alert.at, alert.side, alert.market, alert.line, alert.odd)
            if key not in cache:
                cache[key] = settle(session, alert)
            return cache[key]

        alerts.settle = cached_settle  # type: ignore[assignment]
        matches = replay.finished_matches(db, SINCE, now)
        kickoff = {m.id: as_utc(m.kickoff_utc) for m in matches}
        results = [replay.ReplayResult() for _ in plan]
        for i, match in enumerate(matches, 1):
            steps = replay.load_steps(db, match)
            for (_, _, config), result in zip(plan, results, strict=True):
                replay.replay_steps(db, config, match, steps, result)
            db.expunge_all()
            if i % 100 == 0:
                print(f"{i}/{len(matches)} jogos", flush=True)
        alerts.settle = settle
        rows: dict[str, list[dict[str, Any]]] = {}
        for (family, label, _), result in zip(plan, results, strict=True):
            rows.setdefault(family, []).append(
                {
                    "label": label,
                    "all": metrics(result.entries),
                    "discovery": metrics([e for e in result.entries if kickoff[e["match_id"]] < SPLIT]),
                    "check": metrics([e for e in result.entries if kickoff[e["match_id"]] >= SPLIT]),
                }
            )
        OUT.write_text(json.dumps({"games": len(matches), "rules": rows}, ensure_ascii=False, indent=1), "utf-8")
        print(f"{len(plan)} variações em {len(matches)} jogos → {OUT}")
        if args.register:
            from intellisports.services.observation import protocol_hash

            user = db.scalars(select(User).order_by(User.created_at).limit(1)).one()
            names = {
                "over_ft_late": "Over FT mais tarde (70'–87'), sem posse, pressão e APPM recente",
                "over_ht_pressure": "Over HT com pressão maior (pico 60–80), sem posse, APPM recente",
            }
            for family, items in rows.items():
                found = [
                    r
                    for r in items
                    if (r["discovery"].get("n") or 0) >= 10
                    and (r["check"].get("n") or 0) >= 5
                    and r["discovery"]["p"] < 0.05
                    and r["check"]["excess"] > 0
                ]
                key = f"explore_hack_v2_{family}_v1"
                protocol = {
                    "key": key,
                    "version": 1,
                    "counts_in_n": True,
                    "name": f"Exploração do analista (2ª rodada): {names[family]}",
                    "hypothesis": "Entrar mais tarde ou com pressão/APPM maiores acerta mais do que a odd do minuto.",
                    "rule": f"{len(items)} variações no replay, em todos os jogos com fotos desde 25/11/2026.",
                    "criterion": (
                        "Descritivo: achado só se p < 0,05 na descoberta (25/11–11/12, 10+ entradas) e sobra positiva "
                        "na conferência (12/12 em diante, 5+ entradas)."
                    ),
                    "deadline": now.date().isoformat(),
                }
                summary = (
                    f"{len(found)} de {len(items)} variações acima da odd nas duas partes: "
                    + "; ".join(r["label"] for r in found[:3])
                    if found
                    else f"Nenhuma das {len(items)} variações acertou acima da odd nas duas partes."
                )
                if db.scalar(select(ProtocolRegistration).where(ProtocolRegistration.key == key)) is None:
                    db.add(
                        ProtocolRegistration(
                            user_id=user.id,
                            key=key,
                            registered_at=now,
                            protocol=protocol,
                            protocol_hash=protocol_hash(protocol),
                            result={"final": {"verdict": "inconclusive" if found else "rejected", "summary": summary}},
                            finished_at=now,
                        )
                    )
                print(family, "→", summary)
            db.commit()


if __name__ == "__main__":
    main()
