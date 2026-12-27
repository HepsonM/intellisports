"""Analista, 7ª rodada (pedido do usuário, 27/12/2026): Hack de gols intensificado nos dois tempos.

Ideias do usuário: no 1º tempo, intensificar chutes por minuto, posse, pressão e xG; no fim, olhar o índice de gol do
time nos últimos jogos e no 2º tempo, pressão maior, e os chutes do jogo inteiro (o 2º tempo complementa o 1º, sem
isolar os tempos); escanteio não entra; o 2º tempo tem mais acréscimo (versão com a janela mais tarde).

Versões (sobre o Hack v3 Over HT #87 e Over FT #88; placar empate ou −1, sem um a menos, odd 1,70+, uma por jogo):

- H1 (22'–35'): pressão 80+ por 2 min, 3+ chutes e 1+ chute no gol do time em 10 min, xG 10' 0,30+, posse no jogo 55%+;
- H2: H1 + o time marcou no 1º tempo em 6+ dos últimos 10 jogos no mesmo mando;
- H3: H2 com pressão 70+ (o peso fica nos chutes);
- F1 (78'–82'): pressão 80+ por 2 min, 12+ chutes e 4+ chutes no gol do time no jogo, chutes do 2º tempo ≥ os do 1º,
  2+ chutes em 10 min;
- F2: F1 + o time marcou no 2º tempo em 6+ dos últimos 10 jogos no mesmo mando e fez 1,3+ gols por jogo neles;
- F3: F2 em 83'–87' (acréscimo maior no 2º tempo).

Descoberta até 11/12, conferência depois. Cada versão soma 1 no N (`explore_hack_round7_<versão>_v1`, com --register).

    docker compose run --rm --no-deps api-dev python scripts/analyze_hack_round7.py [--register]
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

OUT = Path("data/analysis/hack_round7.json")
HT_CFG = {
    "pressure_min": 80.0,
    "pressure_minutes": 2,
    "min_shots_10": 3,
    "min_shots_on_10": 1,
    "min_xg_10": 0.3,
    "min_possession_total": 55.0,
}
FT_CFG = {"pressure_min": 80.0, "pressure_minutes": 2, "min_shots_10": 2, "min_shots_on_total": 4}
FT_SPEC = {"total_shots": 12, "second_ge_first": True}
FT_HIST = {**FT_SPEC, "half": "2", "hist_hits": 6, "team_avg": 1.3}
VERSIONS: dict[str, dict[str, Any]] = {
    "H1": {
        "rule": 87,
        "cfg": HT_CFG,
        "spec": {},
        "text": "pressão 80+ 2 min, 3+ chutes, 1+ no gol e xG 0,30+ em 10', posse 55%+",
    },
    "H2": {
        "rule": 87,
        "cfg": HT_CFG,
        "spec": {"half": "1", "hist_hits": 6},
        "text": "H1 + gol do time no 1º tempo em 6+ de 10",
    },
    "H3": {
        "rule": 87,
        "cfg": {**HT_CFG, "pressure_min": 70.0},
        "spec": {"half": "1", "hist_hits": 6},
        "text": "H2 com pressão 70+",
    },
    "F1": {
        "rule": 88,
        "cfg": FT_CFG,
        "spec": FT_SPEC,
        "text": "pressão 80+ 2 min, 12+ chutes e 4+ no gol no jogo, 2º tempo ≥ 1º",
    },
    "F2": {
        "rule": 88,
        "cfg": FT_CFG,
        "spec": FT_HIST,
        "text": "F1 + gol do time no 2º tempo em 6+ de 10 e 1,3+ gols/jogo",
    },
    "F3": {
        "rule": 88,
        "cfg": {**FT_CFG, "minute_from": 83, "minute_to": 87, "no_goal_from": 83, "no_goal_to": 87},
        "spec": FT_HIST,
        "text": "F2 em 83'–87'",
    },
}


def _stat(snap: Any, side: str, key: str) -> float:
    value = ((snap.stats or {}).get(side) or {}).get(key)
    return float(value) if isinstance(value, int | float) else 0.0


def shots_ok(prefix: list[Any], side: str, spec: dict[str, Any]) -> bool:
    """Chutes do jogo inteiro (1º + 2º tempo) e o 2º tempo pelo menos igual ao 1º, só com as fotos até agora."""
    last = prefix[-1]
    total = _stat(last, side, "shots")
    if total < spec.get("total_shots", 0):
        return False
    if spec.get("second_ge_first"):
        first = [s for s in prefix if s.status in ("1H", "HT")]
        if not first:
            return False
        first_half = _stat(first[-1], side, "shots")
        if total - first_half < first_half:
            return False
    return True


def team_history_ok(db: Session, match: Match, side: str, spec: dict[str, Any], cache: dict[Any, bool]) -> bool:
    """Últimos 10 jogos do time no mesmo mando, antes do apito: gols do próprio time no tempo e média de gols."""
    key = (match.id, side, spec.get("half"), spec.get("hist_hits"), spec.get("team_avg"))
    if key in cache:
        return cache[key]
    home = side == "home"
    team_col = Match.home_team_id if home else Match.away_team_id
    team = match.home_team_id if home else match.away_team_id
    goals_col, ht_col = (Match.home_goals, Match.home_goals_ht) if home else (Match.away_goals, Match.away_goals_ht)
    rows = db.execute(
        select(goals_col, ht_col)
        .where(
            team_col == team,
            Match.kickoff_utc < match.kickoff_utc,
            Match.status == "finished",
            goals_col.is_not(None),
            ht_col.is_not(None),
        )
        .order_by(Match.kickoff_utc.desc())
        .limit(10)
    ).all()
    pairs = [(int(g), int(h)) for g, h in rows if g is not None and h is not None]
    ok = len(pairs) >= 8
    if ok:
        first = spec["half"] == "1"
        hits = sum(1 for g, h in pairs if (h if first else g - h) > 0)
        ok = hits >= spec["hist_hits"]
        if ok and spec.get("team_avg"):
            ok = sum(g for g, _ in pairs) / len(pairs) >= spec["team_avg"]
    cache[key] = ok
    return ok


class Filtered:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.spec: dict[str, Any] = {}
        self.match: Match | None = None
        self.hist: dict[Any, bool] = {}
        self.original = alerts.check

    def __call__(self, config: Any, prefix: Any, points: Any, seen: Any, possession: Any, favorite: Any) -> Any:
        result = self.original(config, prefix, points, seen, possession, favorite)
        if not result.ok or result.side is None or self.match is None or not self.spec:
            return result
        if not shots_ok(prefix, result.side, self.spec):
            return alerts.Check(False, None, "chutes do jogo")
        if self.spec.get("half") and not team_history_ok(self.db, self.match, result.side, self.spec, self.hist):
            return alerts.Check(False, None, "histórico do time")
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
            for r in db.scalars(select(AlertRule).where(AlertRule.id.in_((87, 88))))
        }
        plan: list[tuple[str, alerts.RuleConfig, dict[str, Any]]] = [
            ("HT atual", rules[87], {}),
            ("FT atual", rules[88], {}),
            (
                "FT atual 83'–87'",
                variant(rules[88], {"minute_from": 83, "minute_to": 87, "no_goal_from": 83, "no_goal_to": 87}),
                {},
            ),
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

        wrapper = Filtered(db)
        alerts.settle = cached_settle  # type: ignore[assignment]
        alerts.check = wrapper  # type: ignore[assignment]
        matches = replay.finished_matches(db, SINCE, now)
        kickoff = {m.id: as_utc(m.kickoff_utc) for m in matches}
        results = [replay.ReplayResult() for _ in plan]
        for i, match in enumerate(matches, 1):
            steps = replay.load_steps(db, match)
            wrapper.match = match
            for (_, config, spec), result in zip(plan, results, strict=True):
                wrapper.spec = spec
                replay.replay_steps(db, config, match, steps, result)
            db.expunge_all()
            if i % 100 == 0:
                print(f"{i}/{len(matches)} jogos", flush=True)
        alerts.settle = settle
        alerts.check = wrapper.original

        report: dict[str, Any] = {"games": len(matches), "split": SPLIT.isoformat(), "rows": []}
        for (label, _, _), result in zip(plan, results, strict=True):
            found = result.entries
            row: dict[str, Any] = {
                "version": label,
                "all": metrics(found),
                "discovery": metrics([e for e in found if kickoff[e["match_id"]] < SPLIT]),
                "check": metrics([e for e in found if kickoff[e["match_id"]] >= SPLIT]),
            }
            report["rows"].append(row)
            a, d, c = row["all"], row["discovery"], row["check"]
            print(
                f"{label:18} | n {a.get('n', 0):3} acerto {a.get('hit_rate', 0):.0%} casa {a.get('market', 0):.0%} "
                f"lucro {a.get('profit', 0):+.2f} odd {a.get('avg_odd', 0)} | desc n {d.get('n', 0)} sobra "
                f"{d.get('excess', 0):+.2f} p {d.get('p', '-')} | conf n {c.get('n', 0)} sobra "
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
                    "key": f"explore_hack_round7_{name}_v1",
                    "version": 1,
                    "counts_in_n": True,
                    "name": f"Exploração do analista: Hack de gols intensificado, versão {name}",
                    "hypothesis": "Chutes do jogo, pressão maior e gols do time no tempo acertam mais que a odd.",
                    "rule": f"Regra {v['rule']} + {v['text']}; replay desde 25/11/2026.",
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
