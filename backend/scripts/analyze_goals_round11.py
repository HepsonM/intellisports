"""Analista, 11ª rodada (pedido do usuário, 28/12/2026): quem pressiona já ganhando × odd de "mais um gol".

O levantamento descritivo (`survey_goal_windows.py`) mostrou que, do 75' ao fim, sai gol em 71% dos jogos em que o time
com pressão 55+ já está ganhando (70% até 11/12, 71% depois; 69 jogos), contra 52% no geral. Falta saber se a casa já
embute isso no preço.

Versões, sobre o Hack v3 Over FT (#88: "mais um gol" na linha limite até o fim, sem um a menos, uma por jogo), com a
janela de entrada no 75'–85', sem o aborto por gol, sem a restrição de placar e odd 1,40+:

- G: o time com pressão 55+ no minuto está ganhando (qualquer diferença);
- G70: o mesmo com pressão 70+.

Descoberta até 11/12, conferência depois. Cada versão soma 1 no N (`explore_goals_round11_<versão>_v1`, com
--register).

    docker compose run --rm --no-deps api-dev python scripts/analyze_goals_round11.py [--register]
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

OUT = Path("data/analysis/goals_round11.json")
BASE = {
    "minute_from": 75,
    "minute_to": 85,
    "no_goal_from": None,
    "no_goal_to": None,
    "pressure_side": "either",
    "pressure_min": 55.0,
    "pressure_minutes": 1,
    "focus_score": None,
    "min_odd": 1.4,
}
VERSIONS: dict[str, dict[str, Any]] = {
    "G": {"rule": 88, "cfg": BASE, "spec": {"ahead": True}, "text": "pressão 55+ e ganhando, 75'–85'"},
    "G70": {
        "rule": 88,
        "cfg": {**BASE, "pressure_min": 70.0},
        "spec": {"ahead": True},
        "text": "pressão 70+ e ganhando, 75'–85'",
    },
}


class Filtered:
    def __init__(self) -> None:
        self.spec: dict[str, Any] = {}
        self.original = alerts.check

    def __call__(self, config: Any, prefix: Any, points: Any, seen: Any, possession: Any, favorite: Any) -> Any:
        result = self.original(config, prefix, points, seen, possession, favorite)
        if not result.ok or not self.spec.get("ahead") or result.side is None:
            return result
        last = prefix[-1]
        mine, theirs = (
            (last.home_goals, last.away_goals) if result.side == "home" else (last.away_goals, last.home_goals)
        )
        if mine <= theirs:
            return alerts.Check(False, None, "time em foco não está ganhando")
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
            for r in db.scalars(select(AlertRule).where(AlertRule.id.in_((88,))))
        }
        loose = {**BASE, "pressure_min": 0.0}
        plan: list[tuple[str, alerts.RuleConfig, dict[str, Any]]] = [
            ("FT atual (88)", rules[88], {}),
            ("75'–85' sem condição", variant(rules[88], loose), {}),
            ("75'–85' pressão 55+", variant(rules[88], BASE), {}),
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
                    "key": f"explore_goals_round11_{name}_v1",
                    "version": 1,
                    "counts_in_n": True,
                    "name": f"Exploração do analista: quem pressiona ganhando contra mais um gol, versão {name}",
                    "hypothesis": "Time que pressiona já ganhando no fim: sai mais gol do que a odd previa.",
                    "rule": f"Regra {v['rule']} com {v['text']}; replay desde 25/11/2026.",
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
