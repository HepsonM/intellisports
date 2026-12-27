"""Levantamento do validador de entradas (pedido do usuário, 27/12/2026).

Para cada entrada de gols do Hack no período (replay das regras 87 e 88 desde 25/11 e entradas reais das regras Hack de
gols desde 19/12), marca as ressalvas que um "agente especialista" de regras fixas daria no minuto do disparo, só com
o que se sabia até ali:

- lance isolado: pênalti do time em foco ou salto de xG de 0,30+ entre duas fotos, nos últimos 6 min;
- chutes do outro lado: o adversário chutou mais que o time em foco nos últimos 10 min;
- sem chute no gol: o time em foco não acertou o gol nos últimos 10 min;
- buraco nos dados: duas fotos seguidas com 4+ min de distância nos últimos 10 min;
- odd perto do mínimo: abaixo de 1,80.

Compara o acerto de cada grupo com o que a casa sem margem previa. Exploração: soma 1 no N
(`explore_entry_validator_v1`, com --register). Nenhuma ressalva vira filtro sem registro novo.

    docker compose run --rm --no-deps api-dev python scripts/survey_entry_validator.py [--register]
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
from intellisports.models import AlertEvent, AlertRule, ProtocolRegistration, User, as_utc  # noqa: E402
from intellisports.services import alerts, replay  # noqa: E402

OUT = Path("data/analysis/entry_validator.json")
REAL_SINCE = datetime(2026, 12, 19, 3, tzinfo=UTC)
FLAGS = {
    "isolated": "lance isolado (pênalti ou salto de xG)",
    "opponent_shots": "adversário chutou mais em 10'",
    "no_shot_on": "sem chute no gol em 10'",
    "data_gap": "buraco de 4+ min nas fotos",
    "low_odd": "odd abaixo de 1,80",
}


def _stat(snap: Any, side: str, key: str) -> float:
    value = ((snap.stats or {}).get(side) or {}).get(key)
    return float(value) if isinstance(value, int | float) else 0.0


def _window(prefix: list[Any], side: str, key: str, minutes: int = 10) -> float:
    now = prefix[-1]
    before = [s for s in prefix if s.minute <= now.minute - minutes]
    start = _stat(before[-1], side, key) if before else 0.0
    return _stat(now, side, key) - start


def flags_of(step: replay.Step, side: str, odd: float) -> list[str]:
    minute = step.snap.minute
    other = "away" if side == "home" else "home"
    out = []
    recent = [s for s in step.prefix if s.minute >= minute - 6]
    penalty = any(e.side == side and "enalty" in (e.detail or "") and e.minute >= minute - 6 for e in step.seen)
    jump = any(_stat(b, side, "xg") - _stat(a, side, "xg") >= 0.30 for a, b in zip(recent, recent[1:], strict=False))
    if penalty or jump:
        out.append("isolated")
    if _window(step.prefix, other, "shots") > _window(step.prefix, side, "shots"):
        out.append("opponent_shots")
    if _window(step.prefix, side, "shots_on") <= 0:
        out.append("no_shot_on")
    last10 = [s.minute for s in step.prefix if s.minute >= minute - 10]
    if any(b - a >= 4 for a, b in zip(last10, last10[1:], strict=False)):
        out.append("data_gap")
    if odd < 1.80:
        out.append("low_odd")
    return out


def step_at(steps: list[replay.Step], at: datetime | None, minute: int) -> replay.Step | None:
    if at is not None:
        before = [s for s in steps if s.at <= at]
        if before:
            return before[-1]
    same = [s for s in steps if s.snap.minute == minute]
    return same[0] if same else None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true", help="grava a exploração (+1 no N)")
    args = parser.parse_args()
    now = datetime.now(UTC)
    engine = create_engine(get_settings().database_url.get_secret_value())
    with Session(engine) as db:
        configs = {
            r.id: alerts.RuleConfig.model_validate(r.config)
            for r in db.scalars(select(AlertRule).where(AlertRule.id.in_((87, 88))))
        }
        goal_rules = {
            r.id: r.name
            for r in db.scalars(select(AlertRule))
            if str((r.config or {}).get("target", "")).startswith("goals") and "Hack" in (r.name or "")
        }
        real = list(
            db.scalars(
                select(AlertEvent).where(
                    AlertEvent.rule_id.in_(goal_rules), AlertEvent.at >= REAL_SINCE, AlertEvent.odd.is_not(None)
                )
            )
        )
        real_by_match: dict[int, list[AlertEvent]] = {}
        for ev in real:
            real_by_match.setdefault(ev.match_id, []).append(ev)

        rows: list[dict[str, Any]] = []
        matches = replay.finished_matches(db, SINCE, now)
        for i, match in enumerate(matches, 1):
            steps = replay.load_steps(db, match)
            if not steps:
                continue
            for rid, config in configs.items():
                result = replay.ReplayResult()
                replay.replay_steps(db, config, match, steps, result)
                for e in result.entries:
                    step = step_at(steps, None, e["minute"])
                    if step and e["odd"] is not None:
                        rows.append(
                            {
                                **e,
                                "source": f"replay {rid}",
                                "kickoff": as_utc(match.kickoff_utc),
                                "flags": flags_of(step, e["side"], e["odd"]),
                            }
                        )
            for ev in real_by_match.get(match.id, []):
                step = step_at(steps, as_utc(ev.at), ev.minute)
                if step is None or ev.side is None or ev.odd is None:
                    continue
                rows.append(
                    {
                        "match_id": match.id,
                        "minute": ev.minute,
                        "side": ev.side,
                        "odd": ev.odd,
                        "fair": ev.fair,
                        "profit": alerts.settle(db, ev),
                        "source": "real",
                        "kickoff": as_utc(match.kickoff_utc),
                        "flags": flags_of(step, ev.side, ev.odd),
                    }
                )
            db.expunge_all()
            if i % 100 == 0:
                print(f"{i}/{len(matches)} jogos", flush=True)

        def table(subset: list[dict[str, Any]], title: str) -> list[dict[str, Any]]:
            out = []
            groups = [
                ("todas", subset),
                ("válidas (sem ressalva)", [r for r in subset if not r["flags"]]),
                ("com ressalva", [r for r in subset if r["flags"]]),
            ]
            groups += [(FLAGS[f], [r for r in subset if f in r["flags"]]) for f in FLAGS]
            print(f"\n== {title} ==")
            for label, g in groups:
                m, d, c = (
                    metrics(g),
                    metrics([r for r in g if r["kickoff"] < SPLIT]),
                    metrics([r for r in g if r["kickoff"] >= SPLIT]),
                )
                out.append({"group": label, "all": m, "discovery": d, "check": c})
                print(
                    f"{label:40} n {m.get('n', 0):3} acerto {m.get('hit_rate', 0):.0%} casa {m.get('market', 0):.0%} "
                    f"sobra {m.get('excess', 0):+.2f} p {m.get('p', '-')} lucro {m.get('profit', 0):+.2f} | "
                    f"desc {d.get('n', 0)} {d.get('excess', 0):+.2f} | conf {c.get('n', 0)} {c.get('excess', 0):+.2f}"
                )
            return out

        report: dict[str, Any] = {
            "games": len(matches),
            "replay": table([r for r in rows if r["source"] != "real"], "Replay 87 + 88 desde 25/11"),
            "real": table([r for r in rows if r["source"] == "real"], "Entradas reais Hack de gols desde 19/12"),
        }
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")

        if args.register:
            from intellisports.services.observation import protocol_hash

            user = db.scalars(select(User).order_by(User.created_at).limit(1)).one()
            protocol = {
                "key": "explore_entry_validator_v1",
                "version": 1,
                "counts_in_n": True,
                "name": "Exploração do analista: ressalvas do validador de entradas do Hack de gols",
                "hypothesis": "Entradas sem ressalva acertam mais que a odd; as com ressalva, menos.",
                "rule": "Ressalvas: " + "; ".join(FLAGS.values()) + ". Replay de 87/88 e entradas reais desde 19/12.",
                "criterion": "Descritivo; nenhuma ressalva vira filtro sem pré-registro novo.",
                "deadline": now.date().isoformat(),
            }
            v = next(x for x in report["replay"] if x["group"].startswith("válidas"))["all"]
            f = next(x for x in report["replay"] if x["group"] == "com ressalva")["all"]
            summary = (
                f"Replay: válidas {v.get('n', 0)} entradas, sobra {v.get('excess', 0):+.2f}; com ressalva "
                f"{f.get('n', 0)}, sobra {f.get('excess', 0):+.2f}."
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
            print(summary)
            db.commit()


if __name__ == "__main__":
    main()
