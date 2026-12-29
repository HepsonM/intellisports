"""Analista, 12ª rodada (pedido do usuário, 29/12/2026): adversário com um a menos nas regras ao vivo ativas.

Em Melbourne Victory × Wellington Phoenix (29/12), o Wellington jogou com um a menos desde os 18' e se fechou atrás: o
Melbourne chegou a pressão 100, 31 chutes e 12 escanteios, e as regras 88, 98, 90 e 99 perderam. As regras só excluem o
time em foco com um a menos; nenhuma olha o adversário.

Replay das regras ativas (87, 88, 90, 96, 97, 98, 99, 100) desde 25/11, como estão, com as entradas separadas por:

- R: o adversário do time em foco está com um a menos (ou mais expulsões que o time em foco) no minuto da entrada;
- sem R: o resto.

Para cada grupo, acerto contra a casa sem margem e lucro, na descoberta (até 11/12) e na conferência (depois). Uma
exploração só, que soma 1 no N (`explore_red_opponent_round12_v1`, com --register).

    docker compose run --rm --no-deps api-dev python scripts/analyze_red_opponent_round12.py [--register]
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
from intellisports.models import AlertRule, LiveSnapshot, ProtocolRegistration, User, as_utc  # noqa: E402
from intellisports.services import alerts, replay  # noqa: E402

OUT = Path("data/analysis/red_opponent_round12.json")
RULES = (87, 88, 90, 96, 97, 98, 99, 100)


def reds_at(snaps: list[LiveSnapshot], minute: int) -> tuple[float, float]:
    """Expulsões de cada lado na última foto até o minuto da entrada."""
    before = [s for s in snaps if s.minute is not None and s.minute <= minute]
    if not before:
        return 0.0, 0.0
    st = before[-1].stats or {}
    return (
        float((st.get("home") or {}).get("red") or 0),
        float((st.get("away") or {}).get("red") or 0),
    )


def split(entries: list[dict[str, Any]], kickoff: dict[int, datetime]) -> dict[str, Any]:
    return {
        "all": metrics(entries),
        "discovery": metrics([e for e in entries if kickoff[e["match_id"]] < SPLIT]),
        "check": metrics([e for e in entries if kickoff[e["match_id"]] >= SPLIT]),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true", help="grava a exploração (+1 no N)")
    args = parser.parse_args()
    now = datetime.now(UTC)
    engine = create_engine(get_settings().database_url.get_secret_value())
    with Session(engine) as db:
        rules = {
            r.id: alerts.RuleConfig.model_validate(r.config)
            for r in db.scalars(select(AlertRule).where(AlertRule.id.in_(RULES)))
        }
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
        results = {rid: replay.ReplayResult() for rid in rules}
        tagged: dict[int, list[tuple[dict[str, Any], bool]]] = {rid: [] for rid in rules}
        for i, match in enumerate(matches, 1):
            steps = replay.load_steps(db, match)
            snaps = list(
                db.scalars(
                    select(LiveSnapshot).where(LiveSnapshot.match_id == match.id).order_by(LiveSnapshot.captured_at)
                )
            )
            for rid, config in rules.items():
                result = results[rid]
                before = len(result.entries)
                replay.replay_steps(db, config, match, steps, result)
                for entry in result.entries[before:]:
                    home_red, away_red = reds_at(snaps, entry["minute"])
                    mine, theirs = (home_red, away_red) if entry["side"] == "home" else (away_red, home_red)
                    tagged[rid].append((entry, theirs > mine))
            db.expunge_all()
            if i % 100 == 0:
                print(f"{i}/{len(matches)} jogos", flush=True)
        alerts.settle = settle

        report: dict[str, Any] = {"games": len(matches), "split": SPLIT.isoformat(), "rows": []}
        print(f"{len(matches)} jogos")
        pooled_r: list[dict[str, Any]] = []
        pooled_n: list[dict[str, Any]] = []
        for rid in RULES:
            if rid not in rules:
                continue
            red = [e for e, r in tagged[rid] if r]
            rest = [e for e, r in tagged[rid] if not r]
            pooled_r += red
            pooled_n += rest
            for label, group in (("R", red), ("sem R", rest)):
                row = {"rule": rid, "group": label, **split(group, kickoff)}
                report["rows"].append(row)
                a = row["all"]
                print(
                    f"regra {rid:3} {label:6} | n {a.get('n', 0):3} acerto {a.get('hit_rate', 0):.0%} casa "
                    f"{a.get('market', 0):.0%} lucro {a.get('profit', 0):+.2f} | desc sobra "
                    f"{row['discovery'].get('excess', 0):+.2f} (n {row['discovery'].get('n', 0)}) | conf sobra "
                    f"{row['check'].get('excess', 0):+.2f} (n {row['check'].get('n', 0)})"
                )
        for label, group in (("R (todas)", pooled_r), ("sem R (todas)", pooled_n)):
            row = {"rule": "todas", "group": label, **split(group, kickoff)}
            report["rows"].append(row)
            a, d, c = row["all"], row["discovery"], row["check"]
            print(
                f"{label:14} | n {a.get('n', 0):4} acerto {a.get('hit_rate', 0):.0%} casa {a.get('market', 0):.0%} "
                f"lucro {a.get('profit', 0):+.2f} | desc sobra {d.get('excess', 0):+.2f} p {d.get('p', '-')} "
                f"(n {d.get('n', 0)}) | conf sobra {c.get('excess', 0):+.2f} p {c.get('p', '-')} (n {c.get('n', 0)})"
            )
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")

        if args.register:
            from intellisports.services.observation import protocol_hash

            user = db.scalars(select(User).order_by(User.created_at).limit(1)).one()
            r = next(x for x in report["rows"] if x["group"] == "R (todas)")
            protocol = {
                "key": "explore_red_opponent_round12_v1",
                "version": 1,
                "counts_in_n": True,
                "name": "Exploração do analista: adversário com um a menos nas regras ao vivo ativas",
                "hypothesis": "Com o adversário com um a menos, a pressão infla sem virar gol ou escanteio.",
                "rule": f"Regras {', '.join(map(str, RULES))} como estão; entradas separadas pela expulsão do "
                "adversário no minuto da entrada; replay desde 25/11/2026.",
                "criterion": "Descritivo: só recortes estáveis nas duas partes (até 11/12 e depois) valem como pista.",
                "deadline": now.date().isoformat(),
            }
            a = r["all"]
            summary = (
                f"Adversário com um a menos: {a.get('n', 0)} entradas, {a.get('hits', 0)} acertos contra "
                f"{a.get('expected', 0)} previstos, {a.get('profit', 0):+.2f} u."
            )
            if db.scalar(select(ProtocolRegistration).where(ProtocolRegistration.key == protocol["key"])) is None:
                db.add(
                    ProtocolRegistration(
                        user_id=user.id,
                        key=protocol["key"],
                        registered_at=now,
                        protocol=protocol,
                        protocol_hash=protocol_hash(protocol),
                        result={"final": {"verdict": "rejected", "summary": summary}},
                        finished_at=now,
                    )
                )
                db.commit()
            print("registrado →", summary)


if __name__ == "__main__":
    main()
