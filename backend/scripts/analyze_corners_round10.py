"""Analista, 10ª rodada (pedido do usuário, 28/12/2026): favorito perdendo no fim × odd do asiático de escanteios.

O levantamento descritivo (`survey_corner_windows.py`) mostrou que, do 83' ao fim, sai escanteio em 82% dos jogos com o
favorito perdendo (88% até 11/12, 79% depois), contra 63% com o favorito ganhando; 44% dos escanteios da janela saem no
acréscimo. Falta saber se a casa já embute isso no preço.

Versões, sobre o Hack Canto Asiático FT (#90: linha principal até o fim, odd 1,70+, sem um a menos, uma por jogo), com a
janela de entrada no 83'–87', sem a pressão, sem os escanteios de 5 min e sem o aborto por gol:

- L: o time em foco é o favorito pelas odds pré-jogo e está perdendo (qualquer diferença);
- LD: o favorito está perdendo ou empatando.

Descoberta até 11/12, conferência depois. Cada versão soma 1 no N (`explore_corners_round10_<versão>_v1`, com
--register).

    docker compose run --rm --no-deps api-dev python scripts/analyze_corners_round10.py [--register]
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

OUT = Path("data/analysis/corners_round10.json")
BASE = {
    "minute_from": 83,
    "minute_to": 87,
    "no_goal_from": None,
    "no_goal_to": None,
    "pressure_side": "favorite",
    "pressure_min": 0.0,
    "min_corners_5": 0,
    "focus_score": "level_or_behind",
}
VERSIONS: dict[str, dict[str, Any]] = {
    "L": {"rule": 90, "cfg": BASE, "spec": {"behind": True}, "text": "favorito perdendo, 83'–87'"},
    "LD": {"rule": 90, "cfg": BASE, "spec": {}, "text": "favorito perdendo ou empatando, 83'–87'"},
}


class Filtered:
    def __init__(self) -> None:
        self.spec: dict[str, Any] = {}
        self.original = alerts.check

    def __call__(self, config: Any, prefix: Any, points: Any, seen: Any, possession: Any, favorite: Any) -> Any:
        result = self.original(config, prefix, points, seen, possession, favorite)
        if not result.ok or not self.spec.get("behind") or result.side is None:
            return result
        last = prefix[-1]
        mine, theirs = (
            (last.home_goals, last.away_goals) if result.side == "home" else (last.away_goals, last.home_goals)
        )
        if mine >= theirs:
            return alerts.Check(False, None, "favorito não está perdendo")
        return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true", help="grava as explorações (cada uma +1 no N)")
    args = parser.parse_args()
    now = datetime.now(UTC)
    engine = create_engine(get_settings().database_url.get_secret_value())
    with Session(engine) as db:
        rules = {
            r.id: alerts.RuleConfig.model_validate(r.config)
            for r in db.scalars(select(AlertRule).where(AlertRule.id.in_((90,))))
        }
        loose = {**BASE, "pressure_side": "either", "focus_score": None}
        plan: list[tuple[str, alerts.RuleConfig, dict[str, Any]]] = [
            ("FT atual (90)", rules[90], {}),
            ("83'–87' sem condição", variant(rules[90], loose), {}),
        ]
        for name, v in VERSIONS.items():
            plan.append((name, variant(rules[v["rule"]], v["cfg"]), v["spec"]))

        cache: dict[tuple[Any, ...], float | None] = {}
        settle = alerts.settle

        def cached_settle(session: Session, alert: Any) -> float | None:
            key = (alert.match_id, alert.at, alert.side, alert.market, alert.line, alert.odd)
            if key not in cache:
                cache[key] = settle(session, alert)
            return cache[key]

        wrapper = Filtered()
        alerts.settle = cached_settle  # type: ignore[assignment]
        alerts.check = wrapper  # type: ignore[assignment]
        matches = replay.finished_matches(db, SINCE, now)
        kickoff = {m.id: as_utc(m.kickoff_utc) for m in matches}
        results = [replay.ReplayResult() for _ in plan]
        for i, match in enumerate(matches, 1):
            steps = replay.load_steps(db, match)
            for (_, config, spec), result in zip(plan, results, strict=True):
                wrapper.spec = spec
                replay.replay_steps(db, config, match, steps, result)
            db.expunge_all()
            if i % 100 == 0:
                print(f"{i}/{len(matches)} jogos", flush=True)
        alerts.settle = settle
        alerts.check = wrapper.original

        report: dict[str, Any] = {"games": len(matches), "split": SPLIT.isoformat(), "rows": []}
        print(f"{len(matches)} jogos")
        for (label, _, _), result in zip(plan, results, strict=True):
            found = result.entries
            row: dict[str, Any] = {
                "version": label,
                "all": metrics(found),
                "discovery": metrics([e for e in found if kickoff[e["match_id"]] < SPLIT]),
                "check": metrics([e for e in found if kickoff[e["match_id"]] >= SPLIT]),
                "alerts": len(found),
            }
            report["rows"].append(row)
            a, d, c = row["all"], row["discovery"], row["check"]
            print(
                f"{label:24} | alertas {len(found):3} decididas {a.get('n', 0):3} acerto {a.get('hit_rate', 0):.0%} "
                f"casa {a.get('market', 0):.0%} lucro {a.get('profit', 0):+.2f} odd {a.get('avg_odd', 0)} | desc n "
                f"{d.get('n', 0)} sobra {d.get('excess', 0):+.2f} p {d.get('p', '-')} | conf n {c.get('n', 0)} sobra "
                f"{c.get('excess', 0):+.2f} p {c.get('p', '-')}"
            )
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")

        if args.register:
            from intellisports.services.observation import protocol_hash

            user = db.scalars(select(User).order_by(User.created_at).limit(1)).one()
            for name, v in VERSIONS.items():
                r = next(x for x in report["rows"] if x["version"] == name)
                passed = (
                    (r["discovery"].get("n") or 0) >= 10
                    and (r["check"].get("n") or 0) >= 5
                    and r["discovery"].get("p", 1) < 0.05
                    and r["check"].get("excess", 0) > 0
                )
                protocol = {
                    "key": f"explore_corners_round10_{name}_v1",
                    "version": 1,
                    "counts_in_n": True,
                    "name": f"Exploração do analista: favorito no fim contra o asiático de escanteios, versão {name}",
                    "hypothesis": "Favorito perdendo no fim: a linha de escanteios sai mais do que a odd previa.",
                    "rule": f"Regra {v['rule']} sem pressão, {v['text']}; replay desde 25/11/2026.",
                    "criterion": (
                        "Descritivo: achado só se p < 0,05 na descoberta (até 11/12, 10+ entradas) e sobra positiva "
                        "na conferência (12/12 em diante, 5+ entradas)."
                    ),
                    "deadline": now.date().isoformat(),
                }
                a = r["all"]
                summary = (
                    f"{a.get('n', 0)} entradas, {a.get('hits', 0)} acertos contra {a.get('expected', 0)} previstos, "
                    f"{a.get('profit', 0):+.2f} u. "
                    + ("Passou nas duas partes." if passed else "Não passou nas duas partes.")
                )
                if db.scalar(select(ProtocolRegistration).where(ProtocolRegistration.key == protocol["key"])) is None:
                    db.add(
                        ProtocolRegistration(
                            user_id=user.id,
                            key=protocol["key"],
                            registered_at=now,
                            protocol=protocol,
                            protocol_hash=protocol_hash(protocol),
                            result={"final": {"verdict": "inconclusive" if passed else "rejected", "summary": summary}},
                            finished_at=now,
                        )
                    )
                print(name, "→", summary)
            db.commit()


if __name__ == "__main__":
    main()
