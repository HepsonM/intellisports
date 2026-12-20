"""Analista: chance clara recente quando "mais um gol no jogo" paga 2,00+ (pedido do usuário, 20/12/2026).

Hipótese: no fim do jogo (ou em jogo travado) a casa baixa a chance de gol pelo relógio e talvez não pese o time que
está criando. Mede, nos jogos gravados desde 25/11/2026 (mesmas fotos, odds e liquidação de `analyze_big_chances.py`):

- condição: 1+ chance clara nos últimos 5 min, 1+ e 2+ nos últimos 10 min, de um mesmo time ou somando os dois;
- com e sem placar: time da chance empatando ou perdendo por 1 (somando os dois times: diferença de no máximo 1);
- faixa da odd de "mais um gol no jogo" na foto em que veríamos o selo: 2,00+ e, como contraste, 1,70–2,00;
- mercado: mais um gol no jogo (principal) e próximo gol do time (só nas condições de um time);
- uma entrada por jogo a cada 10 min de jogo; controle sem condição de chance nas duas faixas de odd (fora da conta).

Descoberta até 11/12, conferência depois. "Passou" = acerto acima da casa sem margem com p < 0,05 nas duas metades e
lucro > 0 na conferência. Não usa nada do estudo lacrado `0b11eba3`. Exploração: soma 1 no N
(`explore_big_chances_odd2_v1`).

    docker compose exec api-dev python scripts/analyze_big_chances_odd2.py [--register]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).parent))
from analyze_big_chances import COOLDOWN, Row, match_rows, profit_ci  # noqa: E402
from analyze_hack_rules import SINCE, SPLIT, metrics  # noqa: E402

from intellisports.config import get_settings  # noqa: E402
from intellisports.models import AlertEvent, ProtocolRegistration, User  # noqa: E402
from intellisports.services import alerts, replay  # noqa: E402

OUT = Path("data/analysis/big_chances_odd2.json")
BANDS = {"odd 2,00+": (2.0, 1e9), "odd 1,70–2,00": (1.70, 2.0)}


@dataclass
class Feat:
    row: Row
    team5: int
    team10: int
    both5: int
    both10: int


@dataclass(frozen=True)
class Variation:
    label: str
    cond: Callable[[Feat], bool]
    band: str
    market: str  # "any" ou "team"
    control: bool = False


def features(rows: list[Row]) -> list[Feat]:
    """Chances claras do time e dos dois times nos últimos 5 e 10 min (só fotos até a atual)."""
    seen: dict[str, list[int]] = {"home": [], "away": []}
    out = []
    for r in rows:  # em ordem de foto; a chance da foto atual conta
        if r.chance > 0:
            seen[r.side].append(r.minute)

        def count(side: str, w: int, r: Row = r) -> int:
            return sum(1 for m in seen[side] if r.minute - w < m <= r.minute)

        other = "away" if r.side == "home" else "home"
        t5, t10 = count(r.side, 5), count(r.side, 10)
        out.append(Feat(r, t5, t10, t5 + count(other, 5), t10 + count(other, 10)))
    return out


def plan() -> list[Variation]:
    conds: list[tuple[str, bool, Callable[[Feat], bool]]] = [
        ("time: 1+ chance clara em 5'", True, lambda f: f.team5 >= 1),
        ("time: 1+ chance clara em 10'", True, lambda f: f.team10 >= 1),
        ("time: 2+ chances claras em 10'", True, lambda f: f.team10 >= 2),
        ("dois times: 1+ chance clara em 5'", False, lambda f: f.both5 >= 1),
        ("dois times: 1+ chance clara em 10'", False, lambda f: f.both10 >= 1),
        ("dois times: 2+ chances claras em 10'", False, lambda f: f.both10 >= 2),
    ]
    out: list[Variation] = []
    for band in BANDS:
        for name, team, cond in conds:
            for score in (False, True):
                if score and team:
                    label = f"{name} + empatando ou perdendo por 1"

                    def c(f: Feat, cond: Callable[[Feat], bool] = cond) -> bool:
                        return cond(f) and -1 <= f.row.diff <= 0
                elif score:
                    label = f"{name} + diferença de até 1"

                    def c(f: Feat, cond: Callable[[Feat], bool] = cond) -> bool:
                        return cond(f) and abs(f.row.diff) <= 1
                else:
                    label, c = name, cond
                for mk in ("any", "team") if team else ("any",):
                    out.append(Variation(f"{band} · {label} · {mk}", c, band, mk))
    return out


CONTROLS = [Variation(f"controle {b} · sem condição · any", lambda f: True, b, "any", True) for b in BANDS]


def entries(db: Session, feats: dict[int, list[Feat]], v: Variation, cache: dict[Any, Any]) -> list[dict[str, Any]]:
    lo, hi = BANDS[v.band]
    out: list[dict[str, Any]] = []
    for mid, fs in feats.items():
        last: float | None = None
        for f in fs:
            r = f.row
            if last is not None and r.clock - last < COOLDOWN:
                continue
            regime = r.mkt_any[1]
            if regime is None or not lo <= regime < hi or not v.cond(f):
                continue
            line, odd, fair = r.mkt_any if v.market == "any" else r.mkt_team
            if odd is None or fair is None:
                continue
            side = r.side if v.market == "team" else None
            sk = (mid, r.at, v.market, side, line, odd)
            if sk not in cache:
                alert = AlertEvent(
                    rule_id=0,
                    match_id=mid,
                    at=r.at,
                    minute=r.minute,
                    home_goals=0,
                    away_goals=0,
                    message="",
                    side=side,
                    market="goals_limit_ft" if v.market == "any" else "next_goal_side",
                    line=line,
                    odd=odd,
                    fair=fair,
                )
                cache[sk] = alerts.settle(db, alert)
            last = r.clock
            out.append(
                {"match_id": mid, "minute": r.minute, "late": r.late, "odd": odd, "fair": fair, "profit": cache[sk]}
            )
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true", help="grava a exploração (+1 no N)")
    args = parser.parse_args()
    now = datetime.now(UTC)
    with Session(create_engine(get_settings().database_url.get_secret_value())) as db:
        matches = replay.finished_matches(db, SINCE, now - timedelta(hours=3))
        feats: dict[int, list[Feat]] = {}
        for gi, match in enumerate(matches, 1):
            rows, _ = match_rows(db, match)
            if rows:
                feats[match.id] = features(rows)
            db.expunge_all()
            if gi % 50 == 0:
                print(f"{gi}/{len(matches)} jogos", flush=True)
        variations = plan()
        cache: dict[Any, Any] = {}
        report: dict[str, Any] = {
            "games_used": len(feats),
            "games_discovery": sum(1 for fs in feats.values() if not fs[0].row.late),
            "split": SPLIT.isoformat(),
            "minutes_odd_2plus": sum(
                1 for fs in feats.values() for f in fs if f.row.side == "home" and (f.row.mkt_any[1] or 0) >= 2.0
            ),
            "variations_tested": len(variations),
            "variations": {},
        }
        found = []
        for v in [*CONTROLS, *variations]:
            es = entries(db, feats, v, cache)
            disc = [e for e in es if not e["late"]]
            chk = [e for e in es if e["late"]]
            item = {
                "market": "mais um gol no jogo" if v.market == "any" else "próximo gol do time",
                "avg_minute": round(sum(e["minute"] for e in es) / len(es), 1) if es else None,
                "all": metrics(es),
                "discovery": metrics(disc),
                "check": metrics(chk),
                "profit_all": profit_ci(es),
                "profit_check": profit_ci(chk),
            }
            d, c = item["discovery"], item["check"]
            item["passed"] = (
                not v.control
                and (d.get("n") or 0) >= 10
                and (c.get("n") or 0) >= 5
                and d["p"] < 0.05
                and c["p"] < 0.05
                and c["profit"] > 0
            )
            if item["passed"]:
                found.append(v.label)
            report["variations"][v.label] = item
        report["passed"] = found
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(json.dumps({k: v for k, v in report.items() if k != "variations"}, ensure_ascii=False))
        for name, item in report["variations"].items():
            print(f"\n## {name} passou={item['passed']} minuto médio={item['avg_minute']}")
            for part in ("all", "discovery", "check"):
                print(f"  {part}: {item[part]}")
            print(f"  lucro: {item['profit_all']} | conferência: {item['profit_check']}")

        if args.register:
            from intellisports.services.observation import protocol_hash

            user = db.scalars(select(User).order_by(User.created_at).limit(1)).one()
            study_slug = "explore_big_chances_odd2_v1"
            protocol = {
                "key": study_slug,
                "version": 1,
                "counts_in_n": True,
                "name": "Exploração do analista: chance clara recente com 'mais um gol' a 2,00+",
                "hypothesis": (
                    "No fim do jogo (ou em jogo travado) a casa baixa a chance de gol pelo relógio e não pesa o time "
                    "que está criando: com chance clara recente, sai gol mais do que a odd 2,00+ prevê."
                ),
                "rule": (
                    f"{len(variations)} variações: chance clara recente (1+ em 5', 1+ e 2+ em 10'; um time ou os "
                    "dois), com e sem placar apertado, odd de 'mais um gol' 2,00+ e 1,70–2,00 na foto do selo; "
                    "mais um gol no jogo e próximo gol do time; 1 unidade, uma entrada por jogo a cada 10 min; jogos "
                    "com fotos desde 25/11/2026. Não usa nada do estudo lacrado 0b11eba3."
                ),
                "criterion": (
                    "Descritivo: passou só se o acerto ficar acima da casa sem margem com p < 0,05 na descoberta "
                    "(25/11–11/12, 10+ entradas) e na conferência (12/12 em diante, 5+ entradas) e lucro > 0 na "
                    "conferência."
                ),
                "deadline": now.date().isoformat(),
            }
            ctrl = report["variations"][CONTROLS[0].label]["all"]
            summary = (
                f"{len(found)} de {len(variations)} variações passaram: " + "; ".join(found)
                if found
                else (
                    f"Nenhuma das {len(variations)} variações acertou acima da odd nas duas partes. Controle odd "
                    f"2,00+: {ctrl.get('n')} entradas, acerto {ctrl.get('hit_rate')} contra {ctrl.get('market')} "
                    f"da casa, ROI {ctrl.get('roi')}."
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
