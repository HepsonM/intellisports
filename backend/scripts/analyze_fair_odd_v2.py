"""Analista: entrar só quando a odd da casa for pelo menos a justa do modelo ao vivo v2 (pedido do usuário, 20/12/2026).

"Entrar só quando a odd for pelo menos justa, no tempo da regra; se sair antes, não entrar." A casa nunca paga a própria
odd justa (a margem está dentro dela), então a "odd justa" aqui é a do modelo ao vivo v2 (`forecasting/live_goals.py`:
placar, minuto, expulsões e força pré-jogo pelo mercado; sem pressão nem chutes). Mercado: "mais um gol" (total atual
+ 0,5, linha limite) até o intervalo (22'–35') ou até o fim (75'–85'), como nas regras Hack de gols.

Situações (cada uma, uma entrada por jogo na janela; gol na janela antes da entrada = não entra, como o aborto das
regras):

1. controle: todos os minutos da janela com odd de "mais um gol", sem condição (22'–35' até o intervalo; 75'–85' até o
   fim), sem e com odd mínima 1,70;
2. os minutos em que as regras de gols disparariam, pelas condições registradas: Hack v3 Over HT (87), Hack v3 Over FT
   (88) e Hack v2 Over HT (81).

Filtro: sem filtro × chance do v2 − chance crua da odd (1 ÷ odd) ≥ 0, +3 e +5 pontos. A entrada é o primeiro minuto da
janela em que a situação e o filtro valem juntos (espera dentro da janela, como a odd mínima). Só o que se sabia no
minuto: placar e expulsões vistas até a foto; força pré-jogo pela foto de odds antes do apito (jogo sem odds pré-jogo
fica de fora). Calibração: em todos os minutos do controle, acerto real × v2 × casa sem margem, também por faixa da
diferença v2 − casa.

Descoberta até 11/12, conferência depois. "Passou" = acerto acima da casa sem margem com p < 0,05 nas duas partes e
lucro > 0 na conferência. Exploração: soma 1 no N (`explore_fair_odd_v2_v1`).

    docker compose exec api-dev python scripts/analyze_fair_odd_v2.py [--register]
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).parent))
from analyze_big_chances import profit_ci  # noqa: E402
from analyze_hack_rules import SINCE, SPLIT, metrics, variant  # noqa: E402

from intellisports.config import get_settings  # noqa: E402
from intellisports.forecasting import live_goals  # noqa: E402
from intellisports.models import AlertEvent, AlertRule, ProtocolRegistration, User, as_utc  # noqa: E402
from intellisports.services import alerts, live, replay  # noqa: E402

OUT = Path("data/analysis/fair_odd_v2.json")
RULES = (87, 88, 81)
MARGINS: tuple[float | None, ...] = (None, 0.0, 0.03, 0.05)
CONTROL_OFF: dict[str, Any] = {
    "pressure_side": "none",
    "pressure_min": 0.0,
    "pressure_minutes": 1,
    "red_card": "any",
    "focus_score": None,
    "min_possession_total": 0.0,
    "min_appm_total": 0.0,
    "min_cg_total": 0,
    "recent_shots_on_or": 0,
    "recent_appm_or": 0.0,
    "min_corners_5": 0,
    "min_odd": None,
}


@dataclass(frozen=True)
class Situation:
    label: str
    config: alerts.RuleConfig
    control: bool


def p_goal_until(p: live_goals.Params, lh: float, la: float, start: int, end: int, hg: int, ag: int, rh: int,
                 ra: int) -> float:  # fmt: skip
    """Chance do v2 de sair ao menos um gol do passo `start` até `end` (exclusivo). Sem gol o placar não muda, então
    a chance de nenhum gol é exp(−soma das taxas dos dois times no placar atual): a mesma conta de `outlook`."""
    diff = np.array(hg - ag)
    reds_h = math.exp(p.red_own * rh + p.red_opp * ra)
    reds_a = math.exp(p.red_own * ra + p.red_opp * rh)
    total = 0.0
    for step in live_goals.STEPS[start:end]:
        base = math.exp(p.bucket[step.bucket]) * step.exposure / 90.0
        total += lh * base * reds_h * float(live_goals._state_matrix(p, step.period, diff))
        total += la * base * reds_a * float(live_goals._state_matrix(p, step.period, -diff))
    return 1.0 - math.exp(-total)


def situations(rules: dict[int, AlertRule]) -> list[Situation]:
    ht = alerts.RuleConfig.model_validate(rules[87].config)
    ft = alerts.RuleConfig.model_validate(rules[88].config)
    out: list[Situation] = []
    for base, (a, b), name in ((ht, (22, 35), "HT 22'–35'"), (ft, (75, 85), "FT 75'–85'")):
        win = {"minute_from": a, "minute_to": b, "no_goal_from": a, "no_goal_to": b}
        out.append(Situation(f"controle {name}", variant(base, {**CONTROL_OFF, **win}), True))
        out.append(
            Situation(f"controle {name} · odd 1,70+", variant(base, {**CONTROL_OFF, **win, "min_odd": 1.7}), True)
        )
    for rid in RULES:
        out.append(Situation(f"regra {rid} {rules[rid].name}", alerts.RuleConfig.model_validate(rules[rid].config),
                             False))  # fmt: skip
    return out


def margin_label(m: float | None) -> str:
    return "sem filtro" if m is None else f"odd ≥ justa do v2 (+{m * 100:g} pts)"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true", help="grava a exploração (+1 no N)")
    args = parser.parse_args()
    now = datetime.now(UTC)
    params = live_goals.Params.load()
    if params is None:
        raise SystemExit("modelo ao vivo v2 sem parâmetros ajustados")
    with Session(create_engine(get_settings().database_url.get_secret_value())) as db:
        rules = {r.id: r for r in db.scalars(select(AlertRule).where(AlertRule.id.in_(RULES)))}
        sits = situations(rules)
        entries: dict[tuple[int, float | None], list[dict[str, Any]]] = {
            (si, m): [] for si in range(len(sits)) for m in MARGINS
        }
        calib: dict[int, list[dict[str, Any]]] = {si: [] for si, s in enumerate(sits) if s.control}
        info: Counter[str] = Counter()
        cache: dict[tuple[Any, ...], float | None] = {}
        matches = replay.finished_matches(db, SINCE, now - timedelta(hours=3))
        for gi, match in enumerate(matches, 1):
            (lh, la), source = live.prematch_lambdas(db, match)
            if source.startswith("média padrão"):
                info["sem odds pré-jogo (fora)"] += 1
                continue
            steps = replay.load_steps(db, match)
            if not steps:
                info["sem fotos"] += 1
                continue
            info["jogos usados"] += 1
            late = as_utc(match.kickoff_utc) >= SPLIT
            fired: set[tuple[int, float | None]] = set()
            v2_memo: dict[tuple[int, str], float] = {}
            with alerts.snapshot_cache():

                def settle(at: datetime, minute: int, target: str, line: float, odd: float, fair: float,
                           mid: int = match.id) -> float | None:  # fmt: skip
                    key = (mid, at, target, line, odd)
                    if key not in cache:
                        alert = AlertEvent(
                            rule_id=0,
                            match_id=mid,
                            at=at,
                            minute=minute,
                            home_goals=0,
                            away_goals=0,
                            message="",
                            side=None,
                            market=target,
                            line=line,
                            odd=odd,
                            fair=fair,
                        )
                        cache[key] = alerts.settle(db, alert)
                    return cache[key]

                for k, step in enumerate(steps):
                    snap = step.snap
                    for si, sit in enumerate(sits):
                        cfg = sit.config
                        if not cfg.minute_from <= snap.minute <= cfg.minute_to:
                            continue
                        if all((si, m) in fired for m in MARGINS) and si not in calib:
                            continue
                        verdict = alerts.check(cfg, step.prefix, step.points, step.seen, step.possession, None)
                        if not verdict.ok:
                            continue
                        line, odd, fair = alerts.market_at(step.market, cfg.target, None, snap)
                        if line is None or odd is None or fair is None or not alerts.price_ok(cfg, odd):
                            continue
                        mk = (k, cfg.target)
                        if mk not in v2_memo:
                            start = live_goals.start_step(snap.status, snap.minute, snap.extra)
                            end = (
                                live_goals.SECOND_HALF_START
                                if cfg.target in alerts.HT_TARGETS
                                else len(live_goals.STEPS)
                            )
                            rh, ra = alerts._reds(step.seen, "home"), alerts._reds(step.seen, "away")
                            v2_memo[mk] = p_goal_until(params, lh, la, start, end, snap.home_goals, snap.away_goals,
                                                       rh, ra)  # fmt: skip
                        pv2 = v2_memo[mk]
                        edge = pv2 - 1.0 / odd
                        row = {
                            "match_id": match.id,
                            "late": late,
                            "minute": snap.minute,
                            "score": f"{snap.home_goals}x{snap.away_goals}",
                            "line": line,
                            "odd": odd,
                            "fair": fair,
                            "v2": round(pv2, 4),
                            "edge_raw": round(edge, 4),
                        }
                        need_profit = si in calib or any(
                            (si, m) not in fired and (m is None or edge >= m) for m in MARGINS
                        )
                        if not need_profit:
                            continue
                        profit = settle(step.at, snap.minute, cfg.target, line, odd, fair)
                        if si in calib:
                            calib[si].append({**row, "profit": profit})
                        for m in MARGINS:
                            if (si, m) in fired or (m is not None and edge < m):
                                continue
                            fired.add((si, m))
                            entries[(si, m)].append({**row, "profit": profit})
            db.expunge_all()
            if gi % 50 == 0:
                print(f"{gi}/{len(matches)} jogos", flush=True)

        def v2_block(es: list[dict[str, Any]]) -> dict[str, Any]:
            rows = [e for e in es if e["profit"] is not None and e["profit"] != 0]
            if not rows:
                return {"n": 0}
            hits = sum(1 for e in rows if e["profit"] > 0)
            exp = sum(e["v2"] for e in rows)
            var = sum(e["v2"] * (1 - e["v2"]) for e in rows)
            z = (hits - exp) / math.sqrt(var) if var > 0 else 0.0
            return {
                "v2": round(exp / len(rows), 3),
                "raw_implied": round(sum(1 / e["odd"] for e in rows) / len(rows), 3),
                "z_vs_v2": round(z, 2),
                "brier_v2": round(sum(((e["profit"] > 0) - e["v2"]) ** 2 for e in rows) / len(rows), 4),
                "brier_house": round(sum(((e["profit"] > 0) - e["fair"]) ** 2 for e in rows) / len(rows), 4),
            }

        report: dict[str, Any] = {
            "games_total": len(matches),
            "info": dict(info),
            "split": SPLIT.isoformat(),
            "situations": {},
            "calibration": {},
        }
        found: list[str] = []
        tested = 0
        for si, sit in enumerate(sits):
            block: dict[str, Any] = {}
            for m in MARGINS:
                es = entries[(si, m)]
                disc = [e for e in es if not e["late"]]
                chk = [e for e in es if e["late"]]
                item: dict[str, Any] = {
                    "avg_minute": round(sum(e["minute"] for e in es) / len(es), 1) if es else None,
                    "all": {**metrics(es), **v2_block(es)},
                    "discovery": {**metrics(disc), **v2_block(disc)},
                    "check": {**metrics(chk), **v2_block(chk)},
                    "profit_all": profit_ci(es),
                    "profit_check": profit_ci(chk),
                }
                d, c = item["discovery"], item["check"]
                is_test = m is not None
                tested += is_test
                item["passed"] = (
                    is_test
                    and (d.get("n") or 0) >= 10
                    and (c.get("n") or 0) >= 5
                    and d["p"] < 0.05
                    and c["p"] < 0.05
                    and c["profit"] > 0
                )
                if item["passed"]:
                    found.append(f"{sit.label} · {margin_label(m)}")
                block[margin_label(m)] = item
            report["situations"][sit.label] = block
        for si, rows in calib.items():
            settled = [r for r in rows if r["profit"] is not None and r["profit"] != 0]
            bands: dict[str, Any] = {}
            for lo, hi in ((-1, -0.05), (-0.05, 0.0), (0.0, 0.05), (0.05, 1)):
                sel = [r for r in settled if lo <= r["v2"] - r["fair"] < hi]
                bands[f"v2 − casa {lo * 100:+g} a {hi * 100:+g} pts"] = {**metrics(sel), **v2_block(sel)}
            report["calibration"][sits[si].label] = {
                "minutes": {**metrics(settled), **v2_block(settled)},
                "discovery": {
                    **metrics([r for r in settled if not r["late"]]),
                    **v2_block([r for r in settled if not r["late"]]),
                },  # fmt: skip
                "check": {**metrics([r for r in settled if r["late"]]), **v2_block([r for r in settled if r["late"]])},
                "by_gap": bands,
                "share_odd_at_or_above_v2": round(
                    sum(1 for r in settled if r["edge_raw"] >= 0) / max(1, len(settled)), 3
                ),
            }
        report["variations_tested"] = tested
        report["passed"] = found
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(json.dumps({k: v for k, v in report.items() if k not in ("situations", "calibration")},
                         ensure_ascii=False))  # fmt: skip
        for name, cal in report["calibration"].items():
            print(f"\n# calibração {name}")
            for k, v in cal.items():
                print(f"  {k}: {json.dumps(v, ensure_ascii=False)}")
        for name, block in report["situations"].items():
            for mlabel, item in block.items():
                print(f"\n## {name} · {mlabel} passou={item['passed']} minuto médio={item['avg_minute']}")
                for part in ("all", "discovery", "check"):
                    print(f"  {part}: {item[part]}")
                print(f"  lucro: {item['profit_all']} | conferência: {item['profit_check']}")

        if args.register:
            from intellisports.services.observation import protocol_hash

            user = db.scalars(select(User).order_by(User.created_at).limit(1)).one()
            study_slug = "explore_fair_odd_v2_v1"
            protocol = {
                "key": study_slug,
                "version": 1,
                "counts_in_n": True,
                "name": "Exploração do analista: entrar só com a odd da casa na justa do modelo ao vivo v2 ou acima",
                "hypothesis": (
                    "Quando a odd ao vivo de 'mais um gol' (linha limite) paga pelo menos a odd justa do modelo v2 "
                    "(placar, minuto, expulsões, força pré-jogo), o gol sai mais do que a casa sem margem prevê e há "
                    "lucro depois da margem."
                ),
                "rule": (
                    f"{tested} variações: controle 22'–35' (até o intervalo) e 75'–85' (até o fim), sem e com odd "
                    "mínima 1,70, e os minutos de disparo das regras 87, 88 e 81; filtro v2 − 1/odd ≥ 0, +3 e +5 pts; "
                    "entrada no primeiro minuto da janela em que vale; gol na janela antes = não entra; 1 unidade, "
                    "uma entrada por jogo; jogos com fotos desde 25/11/2026 e odds pré-jogo."
                ),
                "criterion": (
                    "Descritivo: passou só se o acerto ficar acima da casa sem margem com p < 0,05 na descoberta "
                    "(25/11–11/12, 10+ entradas) e na conferência (12/12 em diante, 5+ entradas) e lucro > 0 na "
                    "conferência."
                ),
                "deadline": now.date().isoformat(),
            }
            ctrl_ht = report["situations"][sits[0].label]["odd ≥ justa do v2 (+0 pts)"]["all"]
            ctrl_ft = report["situations"][sits[2].label]["odd ≥ justa do v2 (+0 pts)"]["all"]
            summary = (
                f"{len(found)} de {tested} variações passaram: " + "; ".join(found)
                if found
                else (
                    f"Nenhuma das {tested} variações acertou acima da casa nas duas partes. Controle com odd na justa "
                    f"do v2 ou acima: HT {ctrl_ht.get('n')} entradas, acerto {ctrl_ht.get('hit_rate')} contra "
                    f"{ctrl_ht.get('market')} da casa e {ctrl_ht.get('v2')} do v2, ROI {ctrl_ht.get('roi')}; FT "
                    f"{ctrl_ft.get('n')} entradas, acerto {ctrl_ft.get('hit_rate')} contra {ctrl_ft.get('market')} "
                    f"da casa e {ctrl_ft.get('v2')} do v2, ROI {ctrl_ft.get('roi')}."
                )
            )
            if db.scalar(select(ProtocolRegistration).where(ProtocolRegistration.key == study_slug)) is None:
                db.add(
                    ProtocolRegistration(
                        user_id=user.id,
                        key=study_slug,
                        registered_at=now,
                        protocol=protocol,
                        protocol_hash=protocol_hash(protocol),
                        result={"final": {"verdict": "inconclusive" if found else "rejected", "summary": summary}},
                        finished_at=now,
                    )
                )
                db.commit()
            print("registro →", summary)


if __name__ == "__main__":
    main()
