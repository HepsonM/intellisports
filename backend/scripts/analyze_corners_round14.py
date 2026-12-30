"""Analista, 14ª rodada (pedido do usuário, 30/12/2026): sinal de vida nas corridas de escanteios (regras 92 e 93).

Mesmo teste da 13ª rodada (`analyze_corners_round13.py`) nas outras regras ativas sem condição no minuto: Corrida 7
(92, pico 70+ só no 1º tempo) e Corrida 9 (93). Pedido do usuário: "sem pressão 0 ou chute fica difícil". Também
confere a regra 101 exata.

Em Brisbane Roar × Perth Glory (30/12), a regra 99 (Canto Asiático FT · favorito perdendo, 83'–87', sem pressão)
entrou aos 83' com o jogo parado: nenhum chute nem escanteio dos dois lados de 71' a 86', pressão 0 × 0, APPM 0. O
jogo terminou com 6 escanteios (linha 7,5) e perdeu. Pedido do usuário: "não precisa ser nada muito forte, mas tem
que ter alguma coisa".

Versões da regra 99 como está, com uma condição a mais sobre o time em foco (o favorito perdendo), contada nas fotos
até o minuto da entrada (a regra espera dentro da janela até a condição valer):

- V10: 1+ chute ou escanteio do time em foco nos últimos 10 min;
- V10x2: 2+ chutes e escanteios somados nos últimos 10 min;
- V5: 1+ chute ou escanteio nos últimos 5 min;
- P: pressão do favorito acima de 0 no minuto.

Descoberta até 11/12, conferência depois. Cada versão soma 1 no N (`explore_corners_round13_<versão>_v1`, com
--register).

    docker compose run --rm --no-deps api-dev python scripts/analyze_corners_round13.py [--register]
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
from analyze_hack_rules import SINCE, SPLIT, metrics  # noqa: E402

from intellisports.config import get_settings  # noqa: E402
from intellisports.models import AlertRule, ProtocolRegistration, User, as_utc  # noqa: E402
from intellisports.services import alerts, replay  # noqa: E402

OUT = Path("data/analysis/corners_round14.json")
VERSIONS: dict[str, dict[str, Any]] = {
    "V10": {"spec": {"window": 10, "min": 1}, "text": "1+ chute ou escanteio do time em foco nos últimos 10 min"},
    "V10x2": {"spec": {"window": 10, "min": 2}, "text": "2+ chutes e escanteios do time em foco nos últimos 10 min"},
    "V5": {"spec": {"window": 5, "min": 1}, "text": "1+ chute ou escanteio do time em foco nos últimos 5 min"},
    "P": {"spec": {"pressure": True}, "text": "pressão do time em foco acima de 0 no minuto"},
}


def activity(snapshots: Any, side: str, window: int) -> float:
    """Chutes + escanteios do lado nos últimos `window` minutos, pelas fotos até agora."""
    last = snapshots[-1]
    base = None
    for s in snapshots:
        if s.minute is not None and s.minute <= last.minute - window and s.status == last.status:
            base = s
    if base is None:
        base = next((s for s in snapshots if s.status == last.status), snapshots[0])

    def total(s: Any) -> float:
        st = (s.stats or {}).get(side) or {}
        return float(st.get("shots") or 0) + float(st.get("corners") or 0)

    return total(last) - total(base)


class Filtered:
    def __init__(self) -> None:
        self.spec: dict[str, Any] = {}
        self.original = alerts.check

    def __call__(self, config: Any, prefix: Any, points: Any, seen: Any, possession: Any, favorite: Any) -> Any:
        result = self.original(config, prefix, points, seen, possession, favorite)
        if not result.ok or not self.spec or result.side is None:
            return result
        if self.spec.get("pressure"):
            point = points[-1] if points else None
            value = getattr(point, result.side, 0) if point is not None else 0
            if not value or value <= 0:
                return alerts.Check(False, None, "time em foco sem pressão")
            return result
        if activity(prefix, result.side, self.spec["window"]) < self.spec["min"]:
            return alerts.Check(False, None, "time em foco sem chute nem escanteio recente")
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
            for r in db.scalars(select(AlertRule).where(AlertRule.id.in_((92, 93, 101))))
        }
        plan: list[tuple[str, alerts.RuleConfig, dict[str, Any]]] = [("regra 101 exata", rules[101], {})]
        for rid in (92, 93):
            plan.append((f"regra {rid} atual", rules[rid], {}))
            for name, v in VERSIONS.items():
                plan.append((f"{rid}-{name}", rules[rid], v["spec"]))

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
            for name, v in ((f"{rid}-{n}", {**v, "rid": rid}) for rid in (92, 93) for n, v in VERSIONS.items()):
                r = next(x for x in report["rows"] if x["version"] == name)
                passed = (
                    (r["discovery"].get("n") or 0) >= 10
                    and (r["check"].get("n") or 0) >= 5
                    and r["discovery"].get("p", 1) < 0.05
                    and r["check"].get("excess", 0) > 0
                )
                protocol = {
                    "key": f"explore_corners_round14_{name}_v1",
                    "version": 1,
                    "counts_in_n": True,
                    "name": f"Exploração do analista: sinal de vida nas corridas de escanteios, versão {name}",
                    "hypothesis": "Quem ainda ataca no 2º tempo chega mais aos N escanteios que a odd previa.",
                    "rule": f"Regra {v['rid']} com {v['text']}; replay desde 25/11/2026.",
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
