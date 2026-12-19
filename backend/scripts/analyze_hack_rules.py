"""Analista das regras Hack v2 (pedido do usuário, 19/12/2026).

Para cada regra, mede no replay dos jogos gravados (fotos minuto a minuto desde 25/11/2026) se cada condição faz o
time acertar MAIS do que a odd do minuto já previa (casa sem margem):

- tirar uma condição de cada vez da regra completa ("sem X");
- colocar uma condição de cada vez, em vários cortes, sobre a regra mínima (só janela, mercado, odd mínima e aborto);
- ponto de entrada: a janela dividida em pedaços; e a odd mínima em vários valores.

Descoberta em 25/11–11/12 e conferência em 12/12 em diante (jogos que não escolheram nada). Medida principal: sobra
de acerto = (acertos − acertos previstos pela casa) ÷ entradas, com z unilateral. É exploração: cada regra soma 1 no N
(registro `explore_hack_v2_<regra>_v1`, já concluído com o resumo); nada daqui vira regra sem registro novo, que vale
só daqui para frente.

Atenção (19/12/2026): nas regras de escanteio "limite", a escada da casa é de 3 vias e começa no total dela + 1; a
linha "total do momento" só tem preço quando a contagem da casa está atrás da nossa. A "sobra" dessas regras é defeito
de medição do mercado, não vantagem (resumo corrigido no registro).

    docker compose exec api-dev python scripts/analyze_hack_rules.py [--register]
"""

from __future__ import annotations

import argparse
import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from intellisports.config import get_settings
from intellisports.models import AlertRule, ProtocolRegistration, User, as_utc
from intellisports.services import alerts, replay

SINCE = datetime(2026, 11, 25, 3, tzinfo=UTC)
SPLIT = datetime(2026, 12, 12, 3, tzinfo=UTC)  # descoberta antes, conferência depois
RULES = {81: "over_ht", 83: "over_ft", 85: "limite_ht", 86: "limite_ft"}
OUT = Path("data/analysis/hack_v2_analyst.json")

# Condição → (valor "desligado", cortes testados sobre a regra mínima).
OFF: dict[str, dict[str, Any]] = {
    "pressão": {"pressure_min": 0.0},
    "posse no jogo": {"min_possession_total": 0.0},
    "APPM no jogo": {"min_appm_total": 0.0},
    "CG no jogo": {"min_cg_total": 0},
    "placar (empate ou −1)": {"focus_score": None},
    "chute no gol OU APPM recente": {"recent_shots_on_or": 0, "recent_appm_or": 0.0},
    "sem um a menos": {"red_card": "any"},
    "escanteio nos últimos 5 min": {"min_corners_5": 0},
}


def grids(base: alerts.RuleConfig) -> dict[str, list[dict[str, Any]]]:
    cg = base.min_cg_total or 4
    out: dict[str, list[dict[str, Any]]] = {
        "pressão": [{"pressure_min": v, "pressure_minutes": m} for v in (40.0, 50.0, 60.0, 70.0) for m in (1, 3)],
        "posse no jogo": [{"min_possession_total": v} for v in (50.0, 55.0, 60.0, 65.0)],
        "APPM no jogo": [{"min_appm_total": v} for v in (0.25, 0.33, 0.4, 0.5)],
        "CG no jogo": [{"min_cg_total": max(1, round(cg * f))} for f in (0.5, 1.0, 1.5)],
        "placar (empate ou −1)": [{"focus_score": "level_or_behind_1"}],
        "chute no gol OU APPM recente": [
            {"recent_shots_on_or": s, "recent_appm_or": a} for s, a in ((1, 0.5), (1, 0.0), (0, 0.5), (2, 0.7))
        ],
        "sem um a menos": [{"red_card": "focus_not_down"}],
    }
    if base.min_corners_5:
        out["escanteio nos últimos 5 min"] = [{"min_corners_5": v} for v in (1, 2)]
    return out


def windows(base: alerts.RuleConfig) -> list[tuple[int, int]]:
    a, b = base.minute_from, base.minute_to
    if b - a >= 9:
        third = (b - a + 1) // 3
        return [(a, a + third - 1), (a + third, a + 2 * third - 1), (a + 2 * third, b)]
    return [(m, m) for m in range(a, b + 1)]


def variant(base: alerts.RuleConfig, update: dict[str, Any]) -> alerts.RuleConfig:
    return alerts.RuleConfig.model_validate({**base.model_dump(), **update})


def minimal(base: alerts.RuleConfig) -> alerts.RuleConfig:
    update: dict[str, Any] = {}
    for off in OFF.values():
        update.update(off)
    return variant(base, update)


def metrics(entries: list[dict[str, Any]]) -> dict[str, Any]:
    rows = [e for e in entries if e["profit"] is not None and e["profit"] != 0 and e["fair"] is not None]
    n = len(rows)
    if not n:
        return {"n": 0}
    hits = sum(1 for e in rows if e["profit"] > 0)
    expected = sum(e["fair"] for e in rows)
    var = sum(e["fair"] * (1 - e["fair"]) for e in rows)
    profit = sum(e["profit"] for e in rows)
    z = (hits - expected) / math.sqrt(var) if var > 0 else 0.0
    return {
        "n": n,
        "hits": hits,
        "expected": round(expected, 2),
        "hit_rate": round(hits / n, 3),
        "market": round(expected / n, 3),
        "excess": round((hits - expected) / n, 3),
        "z": round(z, 2),
        "p": round(0.5 * math.erfc(z / math.sqrt(2)), 3),
        "profit": round(profit, 2),
        "roi": round(profit / n, 3),
        "avg_odd": round(sum(e["odd"] for e in rows) / n, 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true", help="grava as 4 explorações (cada uma +1 no N)")
    args = parser.parse_args()
    now = datetime.now(UTC)
    engine = create_engine(get_settings().database_url.get_secret_value())
    with Session(engine) as db:
        rules = {r.id: r for r in db.scalars(select(AlertRule).where(AlertRule.id.in_(RULES)))}
        plan: list[tuple[int, str, str, alerts.RuleConfig]] = []  # (regra, grupo, rótulo, config)
        for rid, rule in rules.items():
            base = alerts.RuleConfig.model_validate(rule.config)
            mini = minimal(base)
            plan.append((rid, "regra", "completa", base))
            plan.append((rid, "regra", "mínima (só janela, mercado, odd e aborto)", mini))
            for name, off in OFF.items():
                if name == "escanteio nos últimos 5 min" and not base.min_corners_5:
                    continue
                plan.append((rid, "sem", f"completa sem {name}", variant(base, off)))
            for name, cuts in grids(base).items():
                for cut in cuts:
                    label = f"mínima + {name}: " + ", ".join(f"{k}={v}" for k, v in cut.items())
                    plan.append((rid, "com", label, variant(mini, cut)))
            for a, b in windows(base):
                plan.append((rid, "janela", f"completa {a}'–{b}'", variant(base, {"minute_from": a, "minute_to": b})))
                plan.append((rid, "janela", f"mínima {a}'–{b}'", variant(mini, {"minute_from": a, "minute_to": b})))
            for odd in (None, 1.5, 1.9):
                plan.append((rid, "odd", f"completa, odd mínima {odd or 'nenhuma'}", variant(base, {"min_odd": odd})))
                plan.append((rid, "odd", f"mínima, odd mínima {odd or 'nenhuma'}", variant(mini, {"min_odd": odd})))

        # O mesmo lance (jogo, minuto, lado, mercado, linha, odd) liquida igual em todas as variações: calcula uma vez.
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
            for (_, _, _, config), result in zip(plan, results, strict=True):
                replay.replay_steps(db, config, match, steps, result)
            db.expunge_all()
            if i % 50 == 0:
                print(f"{i}/{len(matches)} jogos", flush=True)
        alerts.settle = settle  # type: ignore[assignment]

        report: dict[str, Any] = {"games": len(matches), "since": SINCE.isoformat(), "split": SPLIT.isoformat()}
        report["games_discovery"] = sum(1 for k in kickoff.values() if k < SPLIT)
        report["games_check"] = len(matches) - report["games_discovery"]
        by_rule: dict[str, list[dict[str, Any]]] = {}
        for (rid, group, label, _), result in zip(plan, results, strict=True):
            disc = [e for e in result.entries if kickoff[e["match_id"]] < SPLIT]
            chk = [e for e in result.entries if kickoff[e["match_id"]] >= SPLIT]
            by_rule.setdefault(RULES[rid], []).append(
                {
                    "group": group,
                    "label": label,
                    "all": metrics(result.entries),
                    "discovery": metrics(disc),
                    "check": metrics(chk),
                }
            )
        report["rules"] = by_rule
        report["configs"] = len(plan)
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(f"{len(plan)} variações em {len(matches)} jogos → {OUT}")

        if args.register:
            from intellisports.services.observation import protocol_hash

            user = db.scalars(select(User).order_by(User.created_at).limit(1)).one()
            for rid, key in RULES.items():
                rows = by_rule[key]
                found = [
                    r
                    for r in rows
                    if r["group"] in ("com", "sem", "janela", "odd")
                    and (r["discovery"].get("n") or 0) >= 10
                    and (r["check"].get("n") or 0) >= 5
                    and r["discovery"]["p"] < 0.05
                    and r["check"]["excess"] > 0
                ]
                full = rows[0]["all"]
                protocol = {
                    "key": f"explore_hack_v2_{key}_v1",
                    "version": 1,
                    "counts_in_n": True,
                    "name": f"Exploração do analista: condições da regra {rules[rid].name}",
                    "hypothesis": "Alguma condição do Hack (ou outro corte dela) acerta mais do que a odd do minuto.",
                    "rule": (
                        f"{len(rows)} variações no replay (sem cada condição, cada condição sozinha em vários cortes, "
                        "pedaços da janela e odd mínima), em todos os jogos com fotos desde 25/11/2026."
                    ),
                    "criterion": (
                        "Descritivo: sobra de acerto contra a casa sem margem; achado só se p < 0,05 na descoberta "
                        "(25/11–11/12, 10+ entradas) e sobra positiva na conferência (12/12 em diante, 5+ entradas)."
                    ),
                    "deadline": now.date().isoformat(),
                }
                summary = (
                    f"Regra completa: {full.get('n', 0)} entradas, {full.get('hits', 0)} acertos contra "
                    f"{full.get('expected', 0)} previstos pela casa, {full.get('profit', 0):+.2f} u. "
                    + (
                        f"{len(found)} variação(ões) acima da odd nas duas partes (candidatas a teste novo): "
                        + "; ".join(r["label"] for r in found[:3])
                        if found
                        else "Nenhuma variação acertou acima da odd nas duas partes."
                    )
                )
                exists = db.scalar(select(ProtocolRegistration).where(ProtocolRegistration.key == protocol["key"]))
                if exists is None:
                    db.add(
                        ProtocolRegistration(
                            user_id=user.id,
                            key=protocol["key"],
                            registered_at=now,
                            protocol=protocol,
                            protocol_hash=protocol_hash(protocol),
                            result={"final": {"verdict": "inconclusive" if found else "rejected", "summary": summary}},
                            finished_at=now,
                        )
                    )
                print(key, "→", summary)
            db.commit()


if __name__ == "__main__":
    main()
