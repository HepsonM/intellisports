"""Analista: "mais um gol no 2º tempo" no intervalo, em perna simples e em múltipla (pedido do usuário, 20/12/2026).

"No intervalo, dependendo do jogo, montar as múltiplas com as regras, para sair mais um gol." Mede, nos jogos gravados
desde 25/11/2026 (fotos e odds ao vivo da API-Football):

- perna: no intervalo (primeira foto HT com preço; a casa costuma suspender no intervalo, então, sem preço no HT, a
  primeira foto do 2º tempo com preço até o minuto 50), "mais de (gols atuais + 0,5)" até o fim (`goals_limit_ft`), à
  odd ao vivo dessa foto; sem preço da casa nesse momento, a perna não existe;
- condições do 1º tempo, definidas antes de olhar o resultado: diferença de no máximo 1 gol; pico de pressão 70+ de
  algum time; chutes no gol somados 4+; xG somado 1,0+; APPM próprio do jogo (lances de perigo dos dois times ÷ 45)
  0,50+; cada uma sozinha e 3 combinações (placar + pico; placar + chutes no gol + xG; todas);
- por perna: acerto contra a chance da casa sem margem, unidades, ROI e p unilateral, em descoberta (até 11/12) e
  conferência (depois);
- múltiplas de 2 ou 3 pernas com o intervalo dentro de 15 min da primeira, odd total 2,00 a 3,00, 1 unidade, montadas
  na ordem do intervalo (gulosa, sem repetir jogo), a média de todas as combinações possíveis na mesma janela e a
  faixa natural (2 ou 3 pernas, sem filtro de odd total).

Exploração: soma 1 no N (`explore_halftime_goal_multiples_v1`).

    docker compose exec api-dev python scripts/analyze_halftime_goal_multiples.py [--register]
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).parent))
from analyze_hack_rules import SINCE, SPLIT, metrics  # noqa: E402

from intellisports.config import get_settings  # noqa: E402
from intellisports.models import AlertEvent, LiveOdds, LiveSnapshot, ProtocolRegistration, User, as_utc  # noqa: E402
from intellisports.services import alerts, live_insights, pressure, replay  # noqa: E402

OUT = Path("data/analysis/halftime_goal_multiples.json")
WINDOW = timedelta(minutes=15)
ODD_MIN, ODD_MAX = 2.0, 3.0

Leg = dict[str, Any]
CONDITIONS: dict[str, Callable[[Leg], bool]] = {
    "sem condição (base)": lambda g: True,
    "placar: diferença ≤ 1": lambda g: g["diff"] <= 1,
    "pico de pressão 70+": lambda g: g["peak"] >= 70,
    "chutes no gol 4+": lambda g: g["shots_on"] >= 4,
    "xG 1,0+": lambda g: g["xg"] is not None and g["xg"] >= 1.0,
    "APPM próprio 0,50+": lambda g: g["appm"] is not None and g["appm"] >= 0.5,
    "placar ≤ 1 + pico 70+": lambda g: g["diff"] <= 1 and g["peak"] >= 70,
    "placar ≤ 1 + chutes no gol 4+ + xG 1,0+": lambda g: (
        g["diff"] <= 1 and g["shots_on"] >= 4 and g["xg"] is not None and g["xg"] >= 1.0
    ),
    "todas as cinco": lambda g: (
        g["diff"] <= 1
        and g["peak"] >= 70
        and g["shots_on"] >= 4
        and g["xg"] is not None
        and g["xg"] >= 1.0
        and g["appm"] is not None
        and g["appm"] >= 0.5
    ),
}


def stat(snap: LiveSnapshot, key: str) -> float | None:
    vals = [((snap.stats or {}).get(sd) or {}).get(key) for sd in ("home", "away")]
    if all(v is None for v in vals):
        return None
    return sum(float(v or 0) for v in vals)


def leg_of(db: Session, match: Any, snaps: list[LiveSnapshot], odds: list[LiveOdds]) -> Leg | None:
    """A perna do jogo no intervalo, com as condições do 1º tempo; None sem foto do intervalo ou sem preço."""
    # A casa costuma suspender o mercado no intervalo: sem preço em nenhuma foto HT, vale a primeira foto com preço
    # do começo do 2º tempo (até o minuto 50). As condições são sempre as do 1º tempo (foto do intervalo).
    candidates = [s for s in snaps if s.status == "HT"] + [s for s in snaps if s.status == "2H" and s.minute <= 50]
    first = [s for s in snaps if s.status == "1H"]
    ref = alerts.halftime_snapshot(snaps) or (first[-1] if first else None)
    if ref is None:
        return None
    for snap in candidates:
        at = as_utc(snap.captured_at)
        line, odd, fair = alerts.market_at(replay._market_row(odds, at), "goals_limit_ft", None, snap)
        if odd is None or fair is None or line is None:
            continue
        points = pressure.series(pressure.snapshot_points(first))
        danger_ok = live_insights.has_danger([ref])
        alert = AlertEvent(
            rule_id=0,
            match_id=match.id,
            at=at,
            minute=snap.minute,
            home_goals=snap.home_goals,
            away_goals=snap.away_goals,
            message="",
            side=None,
            market="goals_limit_ft",
            line=line,
            odd=odd,
            fair=fair,
        )
        return {
            "match_id": match.id,
            "at": at,
            "late": as_utc(match.kickoff_utc) >= SPLIT,
            "from_2h": snap.status == "2H",
            "score": f"{snap.home_goals} × {snap.away_goals}",
            "diff": abs(ref.home_goals - ref.away_goals),
            "peak": max((max(p.home, p.away) for p in points if p.minute <= 45), default=0.0),
            "shots_on": stat(ref, "shots_on") or 0.0,
            "xg": stat(ref, "xg"),
            "appm": (
                (live_insights.danger(ref, "home") + live_insights.danger(ref, "away")) / 45 if danger_ok else None
            ),
            "line": line,
            "odd": odd,
            "fair": fair,
            "profit": alerts.settle(db, alert),
        }
    return None


def multi_result(legs: list[Leg]) -> dict[str, Any]:
    odd = math.prod(g["odd"] for g in legs)
    won = all(g["profit"] > 0 for g in legs)
    return {
        "odd": round(odd, 3),
        "fair": math.prod(g["fair"] for g in legs),
        "profit": odd - 1 if won else -1.0,
        "late": legs[0]["late"],
        "match_ids": [g["match_id"] for g in legs],
    }


def greedy_multiples(legs: list[Leg], lo: float = ODD_MIN, hi: float = ODD_MAX) -> list[dict[str, Any]]:
    """Na ordem do intervalo: abre com a perna mais cedo, junta as seguintes dentro de 15 min enquanto a odd total
    não passa do teto (até 3 pernas); fecha com 2+ pernas e odd total no piso. Pernas que sobram ficam de fora."""
    out: list[dict[str, Any]] = []
    pool = sorted(legs, key=lambda g: g["at"])
    i = 0
    while i < len(pool):
        group = [pool[i]]
        odd = pool[i]["odd"]
        j = i + 1
        while j < len(pool) and len(group) < 3 and pool[j]["at"] - group[0]["at"] <= WINDOW:
            if odd * pool[j]["odd"] <= hi:
                group.append(pool[j])
                odd *= pool[j]["odd"]
            j += 1
        if len(group) >= 2 and odd >= lo:
            out.append(multi_result(group))
            used = {g["match_id"] for g in group}
            pool = [g for g in pool if g["match_id"] not in used]  # i passa a apontar a perna seguinte
        else:
            i += 1
    return out


def all_combos(legs: list[Leg]) -> list[dict[str, Any]]:
    """Todas as combinações de 2 ou 3 pernas dentro de 15 min, odd total 2,00–3,00 (média, sem escolher)."""
    pool = sorted(legs, key=lambda g: g["at"])
    out = []
    for i, first in enumerate(pool):
        near = [g for g in pool[i + 1 :] if g["at"] - first["at"] <= WINDOW]
        for size in (1, 2):
            for rest in itertools.combinations(near, size):
                group = [first, *rest]
                if ODD_MIN <= math.prod(g["odd"] for g in group) <= ODD_MAX:
                    out.append(multi_result(group))
    return out


def multi_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    if not n:
        return {"n": 0}
    hits = sum(1 for r in rows if r["profit"] > 0)
    expected = sum(r["fair"] for r in rows)
    var = sum(r["fair"] * (1 - r["fair"]) for r in rows)
    z = (hits - expected) / math.sqrt(var) if var > 0 else 0.0
    profit = sum(r["profit"] for r in rows)
    return {
        "n": n,
        "hits": hits,
        "expected": round(expected, 2),
        "hit_rate": round(hits / n, 3),
        "market": round(expected / n, 3),
        "z": round(z, 2),
        "p": round(0.5 * math.erfc(z / math.sqrt(2)), 3),
        "profit": round(profit, 2),
        "roi": round(profit / n, 3),
        "avg_odd": round(sum(r["odd"] for r in rows) / n, 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true", help="grava a exploração (+1 no N)")
    args = parser.parse_args()
    now = datetime.now(UTC)
    with Session(create_engine(get_settings().database_url.get_secret_value())) as db:
        matches = replay.finished_matches(db, SINCE, now)
        legs: list[Leg] = []
        no_half = no_price = 0
        for gi, match in enumerate(matches, 1):
            snaps = list(
                db.scalars(
                    select(LiveSnapshot)
                    .where(LiveSnapshot.match_id == match.id, LiveSnapshot.source == replay.SOURCE)
                    .where(LiveSnapshot.status.in_(("1H", "HT", "2H")))
                    .order_by(LiveSnapshot.captured_at)
                )
            )
            if not any(s.status in ("HT", "2H") for s in snaps):
                no_half += 1
                db.expunge_all()
                continue
            odds = list(
                db.scalars(select(LiveOdds).where(LiveOdds.match_id == match.id).order_by(LiveOdds.captured_at))
            )
            leg = leg_of(db, match, snaps, odds)
            if leg is None:
                no_price += 1
            elif leg["profit"] is not None:
                legs.append(leg)
            db.expunge_all()
            if gi % 100 == 0:
                print(f"{gi}/{len(matches)} jogos", flush=True)

        report: dict[str, Any] = {
            "games": len(matches),
            "games_discovery": sum(1 for m in matches if as_utc(m.kickoff_utc) < SPLIT),
            "no_halftime_snapshot": no_half,
            "no_price_at_halftime": no_price,
            "legs": len(legs),
            "legs_from_2h": sum(1 for g in legs if g["from_2h"]),
            "with_xg": sum(1 for g in legs if g["xg"] is not None),
            "with_appm": sum(1 for g in legs if g["appm"] is not None),
            "odd_range": [min((g["odd"] for g in legs), default=None), max((g["odd"] for g in legs), default=None)],
            "conditions": {},
        }
        for name, cond in CONDITIONS.items():
            chosen = [g for g in legs if cond(g)]
            disc = [g for g in chosen if not g["late"]]
            chk = [g for g in chosen if g["late"]]
            greedy = greedy_multiples(chosen)
            combos = all_combos(chosen)
            natural = greedy_multiples(chosen, 1.0, math.inf)
            report["conditions"][name] = {
                "legs": {"all": metrics(chosen), "discovery": metrics(disc), "check": metrics(chk)},
                "multiples_greedy": {
                    "all": multi_metrics(greedy),
                    "discovery": multi_metrics([m for m in greedy if not m["late"]]),
                    "check": multi_metrics([m for m in greedy if m["late"]]),
                    "sizes": {str(k): sum(1 for m in greedy if len(m["match_ids"]) == k) for k in (2, 3)},
                },
                "multiples_all_combos": multi_metrics(combos),
                # Faixa natural: 2 ou 3 pernas, sem filtro de odd total (as pernas pagam ~1,2 cada).
                "multiples_natural": {
                    "all": multi_metrics(natural),
                    "discovery": multi_metrics([m for m in natural if not m["late"]]),
                    "check": multi_metrics([m for m in natural if m["late"]]),
                    "odd_range": [
                        min((m["odd"] for m in natural), default=None),
                        max((m["odd"] for m in natural), default=None),
                    ],
                },
            }
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(json.dumps({k: v for k, v in report.items() if k != "conditions"}, ensure_ascii=False))
        for name, item in report["conditions"].items():
            print(f"\n## {name}")
            for part in ("all", "discovery", "check"):
                print(f"  perna {part}: {item['legs'][part]}")
            for part in ("all", "discovery", "check"):
                print(f"  múltipla {part}: {item['multiples_greedy'][part]}")
            print(f"  tamanhos: {item['multiples_greedy']['sizes']}")
            print(f"  todas as combinações: {item['multiples_all_combos']}")
            for part in ("all", "discovery", "check"):
                print(f"  natural {part}: {item['multiples_natural'][part]}")
            print(f"  natural faixa: {item['multiples_natural']['odd_range']}")
            only_ht = [g for g in legs if CONDITIONS[name](g) and not g["from_2h"]]
            print(f"  perna só com preço no HT: {metrics(only_ht)}")

        if args.register:
            from intellisports.services.observation import protocol_hash

            user = db.scalars(select(User).order_by(User.created_at).limit(1)).one()
            study_slug = "explore_halftime_goal_multiples_v1"
            tested = [n for n in CONDITIONS if n != "sem condição (base)"]
            found = [
                n
                for n in tested
                if (report["conditions"][n]["legs"]["discovery"].get("n") or 0) >= 10
                and (report["conditions"][n]["legs"]["check"].get("n") or 0) >= 5
                and report["conditions"][n]["legs"]["discovery"]["p"] < 0.05
                and report["conditions"][n]["legs"]["check"]["excess"] > 0
            ]
            protocol = {
                "key": study_slug,
                "version": 1,
                "counts_in_n": True,
                "name": "Exploração do analista: mais um gol no 2º tempo, no intervalo, em perna e em múltipla",
                "hypothesis": (
                    "Jogos com placar apertado, pressão, chutes no gol, xG ou APPM próprio altos no 1º tempo fazem "
                    "sair mais um gol no 2º tempo mais vezes do que a odd ao vivo do intervalo prevê."
                ),
                "rule": (
                    f"{len(tested)} condições do 1º tempo (5 sozinhas e 3 combinações) sobre a perna 'mais de gols "
                    "atuais + 0,5' à odd do intervalo; múltiplas de 2 ou 3 pernas com intervalo em até 15 min e odd "
                    "total 2,00–3,00; todos os jogos com fotos desde 25/11/2026."
                ),
                "criterion": (
                    "Descritivo: achado só se p < 0,05 na descoberta (25/11–11/12, 10+ pernas) e sobra positiva na "
                    "conferência (12/12 em diante, 5+ pernas)."
                ),
                "deadline": now.date().isoformat(),
            }
            summary = (
                f"{len(found)} de {len(tested)} condições acima da odd nas duas partes: " + "; ".join(found)
                if found
                else f"Nenhuma das {len(tested)} condições acertou acima da odd do intervalo nas duas partes."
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
