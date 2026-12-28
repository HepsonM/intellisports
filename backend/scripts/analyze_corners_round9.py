"""Analista, 9ª rodada (pedido do usuário, 28/12/2026): cantos asiáticos com sequência de escanteios.

Ideia do usuário: em vez de só a pressão de um time, entrar no asiático de escanteios quando há uma sequência de cantos
(3 ou 4 em 10 ou 15 min) e os dois times atacando, com um pouco do "jogo aberto" das regras 97 e 98.

Versões, sobre o Hack Canto Asiático HT (#96: 36'–39', linha até o intervalo, no máximo 1 acima do total da casa) e FT
(#90: 80'–84', linha principal até o fim); placar com diferença de até 1, sem um a menos, odd 1,70+, uma por jogo; sem a
pressão nem as condições de 5 min das regras atuais:

- A: 3+ escanteios do jogo (os dois times) nos últimos 10 min;
- B: 4+ escanteios do jogo nos últimos 15 min;
- C: A + os dois times com 1+ escanteio nos últimos 15 min;
- D: C + jogo aberto (HT: o time em foco não é o favorito, como a 97; FT: posse do time em foco de até 55%, como a 98).

Descoberta até 11/12, conferência depois. Cada versão soma 1 no N (`explore_corners_round9_<versão>_v1`, com
--register).

    docker compose run --rm --no-deps api-dev python scripts/analyze_corners_round9.py [--register]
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

OUT = Path("data/analysis/corners_round9.json")
LOOSE = {"pressure_min": 0.0, "min_corners_5": 0, "min_shots_5": 0}
A = {"c10": 3}
B = {"c15": 4}
C = {"c10": 3, "both15": True}
VERSIONS: dict[str, dict[str, Any]] = {
    "HT-A": {"rule": 96, "cfg": LOOSE, "spec": A, "text": "3+ escanteios do jogo em 10'"},
    "HT-B": {"rule": 96, "cfg": LOOSE, "spec": B, "text": "4+ escanteios do jogo em 15'"},
    "HT-C": {"rule": 96, "cfg": LOOSE, "spec": C, "text": "3+ em 10' e os dois times com escanteio em 15'"},
    "HT-D": {
        "rule": 96,
        "cfg": {**LOOSE, "focus_not_favorite": True},
        "spec": C,
        "text": "HT-C + time em foco não é o favorito",
    },
    "FT-A": {"rule": 90, "cfg": LOOSE, "spec": A, "text": "3+ escanteios do jogo em 10'"},
    "FT-B": {"rule": 90, "cfg": LOOSE, "spec": B, "text": "4+ escanteios do jogo em 15'"},
    "FT-C": {"rule": 90, "cfg": LOOSE, "spec": C, "text": "3+ em 10' e os dois times com escanteio em 15'"},
    "FT-D": {
        "rule": 90,
        "cfg": {**LOOSE, "max_possession_total": 55.0},
        "spec": C,
        "text": "FT-C + posse do time em foco até 55%",
    },
}


def _corners(snap: Any, side: str) -> int:
    value = ((snap.stats or {}).get(side) or {}).get("corners")
    return int(value) if isinstance(value, int | float) else 0


def corners_in(prefix: list[Any], side: str, minutes: int) -> int:
    """Escanteios do lado nos últimos `minutes` minutos, só com as fotos até agora."""
    last = prefix[-1]
    start = last.minute - minutes
    before = [s for s in prefix if s.minute <= start]
    base = _corners(before[-1], side) if before else 0
    return _corners(last, side) - base


def sequence_ok(prefix: list[Any], spec: dict[str, Any]) -> bool:
    both = [corners_in(prefix, side, 10) for side in ("home", "away")]
    both15 = [corners_in(prefix, side, 15) for side in ("home", "away")]
    if sum(both) < spec.get("c10", 0) or sum(both15) < spec.get("c15", 0):
        return False
    return not (spec.get("both15") and min(both15) < 1)


class Filtered:
    def __init__(self) -> None:
        self.spec: dict[str, Any] = {}
        self.original = alerts.check

    def __call__(self, config: Any, prefix: Any, points: Any, seen: Any, possession: Any, favorite: Any) -> Any:
        result = self.original(config, prefix, points, seen, possession, favorite)
        if not result.ok or not self.spec:
            return result
        if not sequence_ok(prefix, self.spec):
            return alerts.Check(False, None, "sequência de escanteios")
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
            for r in db.scalars(select(AlertRule).where(AlertRule.id.in_((90, 96))))
        }
        plan: list[tuple[str, alerts.RuleConfig, dict[str, Any]]] = [
            ("HT atual (96)", rules[96], {}),
            ("FT atual (90)", rules[90], {}),
            ("HT solta, sem sequência", variant(rules[96], LOOSE), {}),
            ("FT solta, sem sequência", variant(rules[90], LOOSE), {}),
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
                    "key": f"explore_corners_round9_{name}_v1",
                    "version": 1,
                    "counts_in_n": True,
                    "name": f"Exploração do analista: cantos asiáticos com sequência de escanteios, versão {name}",
                    "hypothesis": "Sequência de escanteios com os dois times atacando acerta mais que a odd.",
                    "rule": f"Regra {v['rule']} sem pressão + {v['text']}; replay desde 25/11/2026.",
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
