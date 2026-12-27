"""Analista, 6ª rodada (pedido do usuário, 27/12/2026): Hack com finalizações em vez de pressão "pura".

Depois do Cesena × Pisa (pico de pressão 92 vindo de um pênalti perdido), a medição mostrou que as entradas Hack com o
pico causado por um lance só (pênalti ou salto de xG de 0,30+ de uma vez) acertaram 15% contra 44% previstos pela casa.
O usuário pediu para intensificar a regra com chutes no gol, ataques por minuto e o histórico de gols do time no tempo.

Versões, sobre o Hack v3 Over HT (#87) e Over FT (#88), o resto da regra igual:

- A: sem lance isolado (nem pênalti nem salto de xG de 0,30+ do time em foco nos últimos 6 min) + 2+ chutes no gol do
  time em foco nos últimos 10 min;
- B: A + APPM próprio dos últimos 10 min de 0,50+;
- C: A + histórico: gol no tempo da entrada (1º tempo no HT, 2º tempo no FT) em 6+ dos últimos 10 jogos do time em foco
  no mesmo mando, só jogos anteriores e com o placar do intervalo conhecido (8+ jogos);
- D: B + C.

Se uma condição extra falha, a regra espera dentro da janela, como ao vivo. Desfecho: o mercado da própria regra à odd
do minuto, contra a casa sem margem. Descoberta até 11/12, conferência depois. Exploração: cada versão soma 1 no N
(`explore_hack_round6_<versão>_v1`, com --register).

    docker compose run --rm --no-deps api-dev python scripts/analyze_hack_round6.py [--register]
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
from intellisports.models import AlertRule, Match, ProtocolRegistration, User, as_utc  # noqa: E402
from intellisports.services import alerts, replay  # noqa: E402

RULES = {87: "over_ht", 88: "over_ft"}
OUT = Path("data/analysis/hack_round6.json")
ISOLATED_MINUTES = 6
ISOLATED_XG = 0.30
HISTORY_GAMES = 10
HISTORY_MIN_DATA = 8
HISTORY_MIN_HITS = 6
VERSIONS: dict[str, dict[str, Any]] = {
    "A": {"isolated": True, "cfg": {"min_shots_on_10": 2}, "history": False},
    "B": {"isolated": True, "cfg": {"min_shots_on_10": 2, "min_appm_10": 0.5}, "history": False},
    "C": {"isolated": True, "cfg": {"min_shots_on_10": 2}, "history": True},
    "D": {"isolated": True, "cfg": {"min_shots_on_10": 2, "min_appm_10": 0.5}, "history": True},
}
TEXT = {
    "A": "sem lance isolado + 2+ chutes no gol em 10 min",
    "B": "A + APPM 10' de 0,50+",
    "C": "A + gol no tempo em 6+ dos últimos 10 jogos do time (mesmo mando)",
    "D": "A + APPM 10' de 0,50+ + histórico do tempo",
}


def _xg(snap: Any, side: str) -> float:
    value = ((snap.stats or {}).get(side) or {}).get("xg")
    return float(value) if isinstance(value, int | float) else 0.0


def isolated(step: replay.Step, side: str) -> bool:
    """O pico pode ter vindo de um lance só: pênalti do time em foco ou salto de xG de 0,30+ entre duas fotos, nos
    últimos 6 min (só o que se sabia até a foto)."""
    minute = step.snap.minute
    for event in step.seen:
        if event.side == side and "enalty" in (event.detail or "") and minute - ISOLATED_MINUTES <= event.minute:
            return True
    recent = [s for s in step.prefix if s.minute >= minute - ISOLATED_MINUTES]
    return any(_xg(b, side) - _xg(a, side) >= ISOLATED_XG for a, b in zip(recent, recent[1:], strict=False))


def history_ok(db: Session, match: Match, side: str, half: str, cache: dict[Any, bool]) -> bool:
    team = match.home_team_id if side == "home" else match.away_team_id
    key = (match.id, side, half)
    if key in cache:
        return cache[key]
    column = Match.home_team_id if side == "home" else Match.away_team_id
    rows = db.execute(
        select(Match.home_goals, Match.away_goals, Match.home_goals_ht, Match.away_goals_ht)
        .where(
            column == team,
            Match.kickoff_utc < match.kickoff_utc,
            Match.status == "finished",
            Match.home_goals_ht.is_not(None),
            Match.home_goals.is_not(None),
        )
        .order_by(Match.kickoff_utc.desc())
        .limit(HISTORY_GAMES)
    ).all()
    if len(rows) < HISTORY_MIN_DATA:
        cache[key] = False
        return False
    if half == "1":
        hits = sum(1 for h, a, hh, ah in rows if (hh or 0) + (ah or 0) > 0)
    else:
        hits = sum(1 for h, a, hh, ah in rows if (h or 0) + (a or 0) > (hh or 0) + (ah or 0))
    cache[key] = hits >= HISTORY_MIN_HITS
    return cache[key]


class Filtered:
    """Envolve `alerts.check` com as condições extras da versão (o resto do replay é o oficial)."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.spec: dict[str, Any] = {}
        self.half = "1"
        self.match: Match | None = None
        self.step_of: dict[int, replay.Step] = {}
        self.hist: dict[Any, bool] = {}
        self.original = alerts.check

    def __call__(self, config: Any, prefix: Any, points: Any, seen: Any, possession: Any, favorite: Any) -> Any:
        result = self.original(config, prefix, points, seen, possession, favorite)
        if not result.ok or result.side is None or self.match is None:
            return result
        step = self.step_of[id(prefix)]
        if self.spec.get("isolated") and isolated(step, result.side):
            return alerts.Check(False, None, "lance isolado")
        if self.spec.get("history") and not history_ok(self.db, self.match, result.side, self.half, self.hist):
            return alerts.Check(False, None, "histórico do tempo")
        return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true", help="grava as 4 explorações (cada uma +1 no N)")
    args = parser.parse_args()
    now = datetime.now(UTC)
    engine = create_engine(get_settings().database_url.get_secret_value())
    with Session(engine) as db:
        rules = {r.id: r for r in db.scalars(select(AlertRule).where(AlertRule.id.in_(RULES)))}
        plan: list[tuple[int, str, alerts.RuleConfig, dict[str, Any]]] = []
        for rid, rule in rules.items():
            base = alerts.RuleConfig.model_validate(rule.config)
            plan.append((rid, "v3 atual", base, {"isolated": False, "history": False}))
            for name, spec in VERSIONS.items():
                plan.append((rid, name, variant(base, spec["cfg"]), spec))
        cache: dict[tuple[Any, ...], float | None] = {}
        settle = alerts.settle

        def cached_settle(session: Session, alert: Any) -> float | None:
            key = (alert.match_id, alert.at, alert.side, alert.market, alert.line, alert.odd)
            if key not in cache:
                cache[key] = settle(session, alert)
            return cache[key]

        wrapper = Filtered(db)
        alerts.settle = cached_settle  # type: ignore[assignment]
        alerts.check = wrapper  # type: ignore[assignment]
        matches = replay.finished_matches(db, SINCE, now)
        kickoff = {m.id: as_utc(m.kickoff_utc) for m in matches}
        results = [replay.ReplayResult() for _ in plan]
        for i, match in enumerate(matches, 1):
            steps = replay.load_steps(db, match)
            wrapper.match = match
            wrapper.step_of = {id(st.prefix): st for st in steps}
            for (rid, _, config, spec), result in zip(plan, results, strict=True):
                wrapper.spec = spec
                wrapper.half = "1" if RULES[rid] == "over_ht" else "2"
                replay.replay_steps(db, config, match, steps, result)
            db.expunge_all()
            if i % 100 == 0:
                print(f"{i}/{len(matches)} jogos", flush=True)
        alerts.settle = settle
        alerts.check = wrapper.original
        entries = [r.entries for r in results]
        report: dict[str, Any] = {"games": len(matches), "split": SPLIT.isoformat(), "rows": []}
        for (rid, label, _, _), found in zip(plan, entries, strict=True):
            disc = [e for e in found if kickoff[e["match_id"]] < SPLIT]
            chk = [e for e in found if kickoff[e["match_id"]] >= SPLIT]
            row: dict[str, Any] = {
                "rule": RULES[rid],
                "version": label,
                "all": metrics(found),
                "discovery": metrics(disc),
                "check": metrics(chk),
            }
            report["rows"].append(row)
            a, d, c = row["all"], row["discovery"], row["check"]
            print(
                f"{RULES[rid]:8} {label:8} | n {a.get('n', 0):3} acerto {a.get('hit_rate', 0):.0%} casa "
                f"{a.get('market', 0):.0%} lucro {a.get('profit', 0):+.2f} | desc n {d.get('n', 0)} sobra "
                f"{d.get('excess', 0):+.2f} | conf n {c.get('n', 0)} sobra {c.get('excess', 0):+.2f}"
            )
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")

        if args.register:
            from intellisports.services.observation import protocol_hash

            user = db.scalars(select(User).order_by(User.created_at).limit(1)).one()
            for name in VERSIONS:
                rows = [r for r in report["rows"] if r["version"] == name]
                passed = [
                    r
                    for r in rows
                    if (r["discovery"].get("n") or 0) >= 10
                    and (r["check"].get("n") or 0) >= 5
                    and r["discovery"].get("p", 1) < 0.05
                    and r["check"].get("excess", 0) > 0
                ]
                protocol = {
                    "key": f"explore_hack_round6_{name}_v1",
                    "version": 1,
                    "counts_in_n": True,
                    "name": f"Exploração do analista: Hack Over HT/FT versão {name} ({TEXT[name]})",
                    "hypothesis": "Chutes no gol e histórico no lugar da pressão pura acertam mais que a odd.",
                    "rule": f"Hack v3 Over HT (#87) e Over FT (#88) + {TEXT[name]}; replay desde 25/11/2026.",
                    "criterion": (
                        "Descritivo: achado só se p < 0,05 na descoberta (até 11/12, 10+ entradas) e sobra positiva "
                        "na conferência (12/12 em diante, 5+ entradas)."
                    ),
                    "deadline": now.date().isoformat(),
                }
                summary = "; ".join(
                    f"{r['rule']}: {r['all'].get('n', 0)} entradas, {r['all'].get('hits', 0)} acertos contra "
                    f"{r['all'].get('expected', 0)} previstos, {r['all'].get('profit', 0):+.2f} u"
                    for r in rows
                ) + (". Passou nas duas partes." if passed else ". Não passou nas duas partes.")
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
