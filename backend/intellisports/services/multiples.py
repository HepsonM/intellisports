"""Múltiplas pré-live de valor (gols, vitória, escanteios): 2 ou 3 jogos próximos no horário, odd acima da justa.

Pedido do usuário em 28/11/2026: múltiplas de 2 ou 3 jogos, próximos no horário, em que "o que importa é ter odds
justas de valor". Não existe múltipla segura, e a margem da casa se multiplica (~5% por perna vira ~15% na múltipla):
por isso cada perna precisa de valor pelo modelo e a múltipla precisa pagar bem acima da odd justa (1 ÷ chance
combinada do modelo). O valor é a opinião do modelo; o registro mede se ele se confirma. Estudo: fora da banca, do
Agente de Risco e do N; sem notificação (regra 5: nada que empurre a apostar).

Regra v1 (fixa no código desde as primeiras múltiplas registradas):
- pernas de jogos diferentes, com apito dentro de 3 h a partir do primeiro;
- gols: mais ou menos de 1,5, 2,5 ou 3,5 no jogo; vitória: mandante ou visitante (1x2); escanteios: mais ou menos de
  X,5 no jogo;
- cada perna: chance do modelo (com a correção de calibração em vigor) de 55%+, pelo menos 3 pontos acima da casa sem
  margem e odd 1,25–2,30; uma perna por jogo (a de maior valor esperado);
- múltipla: valor esperado pelo modelo (chance combinada × odd total − 1) de +10% ou mais e odd total 1,60–8,00; entre
  as que passam, a de maior chance combinada (2 ou 3 jogos);
- congelada 70 min antes do primeiro apito, na foto antecipada de odds; antes disso, só prévia;
- perde quando uma perna perde; ganha quando todas ganham; perna anulada (jogo cancelado, prorrogação) sai da conta.

Desde 30/11/2026: chances com a calibração v2 (encolhidas na direção da casa) e só escanteios (gols e vitória usam o
modelo de gols reprovado).
"""

import itertools
import math
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.models import LiveSnapshot, Match, MultipleEntry, Team, as_utc
from intellisports.services import calibration, grid_lines, prelive_journal

FAMILIES = {"goals": "Múltipla de gols", "wins": "Múltipla de vitória", "corners": "Múltipla de escanteios"}
# Gols e vitória usam o modelo de gols por time, reprovado no histórico: sem múltiplas novas desde 30/11/2026 (as
# registradas continuam na avaliação). Volta quando um modelo de gols passar no Avaliador.
ACTIVE = ("corners",)
MIN_LEG_PROB = 0.55
MIN_LEG_EDGE = 0.03  # modelo − casa sem margem, em cada perna
LEG_ODDS = (1.25, 2.30)
TOTAL_ODDS = (1.60, 8.00)
MIN_VALUE = 0.10  # chance combinada × odd total − 1
WINDOW = timedelta(hours=3)
HORIZON = timedelta(hours=24)
FREEZE_BEFORE = timedelta(minutes=70)
SETTLE_AFTER = timedelta(hours=3)
SETTLE_AFTER_FINAL = timedelta(minutes=15)
GIVE_UP_AFTER = timedelta(days=7)
SOURCE = "api_football_early"


def _leg_options(
    db: Session, match: Match, family: str, table: dict[str, calibration.Correction]
) -> list[dict[str, Any]]:
    keys: tuple[str, ...] = ("corners",) if family == "corners" else ()
    found = prelive_journal.candidates(db, match.id, SOURCE, keys=keys)
    market = {"goals": "goals_ou", "wins": "goals_1x2", "corners": "corners"}[family]
    if market not in found:
        return []
    book, raw = found[market]
    out = []
    for p in calibration.correct(market, raw, table):
        if family == "goals" and p["line"] not in (1.5, 2.5, 3.5):
            continue
        if family == "wins" and p["side"] not in ("home", "away"):
            continue
        if family == "corners" and float(p["line"]) % 1 != 0.5:
            continue
        odd = p["odd"]
        if odd is None or not (LEG_ODDS[0] <= odd <= LEG_ODDS[1]):
            continue
        if p["model"] < MIN_LEG_PROB or p["model"] - p["market_prob"] < MIN_LEG_EDGE:
            continue
        out.append(
            {
                "match_id": match.id,
                "kickoff": as_utc(match.kickoff_utc).isoformat(),
                "market": market,
                "line": p["line"],
                "side": p["side"],
                "selection_label": p["selection_label"],
                "odd": float(odd),
                "model": float(p["model"]),
                "market_prob": float(p["market_prob"]),
                "book": book,
            }
        )
    return out


def legs(db: Session, family: str, now: datetime, exclude: set[int]) -> list[dict[str, Any]]:
    """A perna mais provável de cada jogo das próximas 24 h que passa nas regras (fora os jogos em `exclude`)."""
    table = calibration.corrections(db)
    games = db.scalars(
        select(Match).where(Match.status == "scheduled", Match.kickoff_utc > now, Match.kickoff_utc <= now + HORIZON)
    ).all()
    out = []
    for match in games:
        if match.id in exclude:
            continue
        options = _leg_options(db, match, family, table)
        if options:
            out.append(max(options, key=lambda o: o["model"] * o["odd"]))  # a de maior valor esperado
    out.sort(key=lambda o: o["kickoff"])
    return out


def best_combo(options: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """2 ou 3 jogos dentro de 3 h com valor (+10% pelo modelo) e odd total 1,60–8,00; a de maior chance combinada."""
    best: tuple[float, float, list[dict[str, Any]]] | None = None
    for i, first in enumerate(options):
        start = datetime.fromisoformat(first["kickoff"])
        window = [o for o in options[i:] if datetime.fromisoformat(o["kickoff"]) <= start + WINDOW]
        window = sorted(window, key=lambda o: -o["model"])[:8]
        for size in (2, 3):
            for combo in itertools.combinations(window, size):
                if first not in combo:
                    continue
                odd = math.prod(o["odd"] for o in combo)
                prob = math.prod(o["model"] for o in combo)
                if not (TOTAL_ODDS[0] <= odd <= TOTAL_ODDS[1]) or prob * odd - 1 < MIN_VALUE:
                    continue
                if best is None or (prob, prob * odd) > best[:2]:
                    best = (prob, prob * odd, sorted(combo, key=lambda o: o["kickoff"]))
    return best[2] if best is not None else None


def _summary(combo: list[dict[str, Any]]) -> dict[str, float]:
    return {
        "odd": round(math.prod(o["odd"] for o in combo), 3),
        "model_prob": round(math.prod(o["model"] for o in combo), 4),
        "market_prob": round(math.prod(o["market_prob"] for o in combo), 4),
    }


def _used(db: Session, family: str, now: datetime) -> set[int]:
    rows = db.scalars(
        select(MultipleEntry).where(MultipleEntry.family == family, MultipleEntry.first_kickoff > now - HORIZON)
    )
    return {leg["match_id"] for row in rows for leg in row.legs}


def freeze(db: Session, now: datetime) -> int:
    from intellisports.services import strategy_review  # tardia: a revisão lê as múltiplas

    added = 0
    for family in ACTIVE:
        if strategy_review.is_cut(db, f"multiple:{family}"):
            continue  # cortada pela revisão: acerto abaixo da casa com 100+ múltiplas; volta só pelo usuário
        combo = best_combo(legs(db, family, now, _used(db, family, now)))
        if combo is None:
            continue
        summary = _summary(combo)
        if not strategy_review.allows(strategy_review.adjustments(db, f"multiple:{family}"), odd=summary["odd"],
                                      edge=summary["model_prob"] - summary["market_prob"]):  # fmt: skip
            continue
        first = datetime.fromisoformat(combo[0]["kickoff"])
        if first > now + FREEZE_BEFORE:
            continue  # ainda é prévia: a combinação pode mudar até 70 min antes do primeiro apito
        db.add(
            MultipleEntry(
                family=family, decided_at=now, first_kickoff=first, legs=combo, **_summary(combo)
            )  # fmt: skip
        )
        added += 1
    if added:
        db.commit()
    return added


def _last_snapshot(db: Session, match_id: int) -> LiveSnapshot | None:
    return db.scalars(
        select(LiveSnapshot)
        .where(LiveSnapshot.match_id == match_id, LiveSnapshot.source == "api_football")
        .order_by(LiveSnapshot.captured_at.desc())
        .limit(1)
    ).first()


def _leg_result(db: Session, leg: dict[str, Any], now: datetime) -> str | None:
    """'won', 'lost', 'void' ou None (ainda sem resultado). "Mais de" já passado ganha ao vivo."""
    match = db.get(Match, leg["match_id"])
    kickoff = datetime.fromisoformat(leg["kickoff"])
    if match is None or match.status in ("cancelled", "postponed"):
        return "void"
    snap = _last_snapshot(db, match.id)
    final = snap is not None and snap.status in ("FT", "AET", "PEN")
    if match.status != "finished" and not final:
        if now > kickoff + GIVE_UP_AFTER:
            return "void"
        if snap is not None and leg["side"] == "over":
            base = "goals" if leg["market"] == "goals_ou" else "corners"
            live = grid_lines.live_counts(db, match, base)
            if live is not None and live[0] + live[1] > float(leg["line"]):
                return "won"
        return None
    if snap is not None and snap.status in ("AET", "PEN"):
        return "void"
    ready = (
        now >= as_utc(snap.captured_at) + SETTLE_AFTER_FINAL
        if snap is not None and snap.status == "FT"
        else now >= kickoff + SETTLE_AFTER
    )
    if not ready:
        return None
    profit = calibration.profit(db, match, leg["market"], float(leg["line"] or 0.0), leg["side"], leg["odd"])
    if profit is None:
        return "void" if now > kickoff + GIVE_UP_AFTER else None
    return "won" if profit > 0 else "lost"


def settle(db: Session, now: datetime) -> int:
    changed = 0
    for row in db.scalars(select(MultipleEntry).where(MultipleEntry.settled_at.is_(None))):
        legs_now = [dict(leg) for leg in row.legs]
        for leg in legs_now:
            if leg.get("result") in ("lost", "void"):
                continue
            result = _leg_result(db, leg, now)
            if result is not None and result != leg.get("result"):
                leg["result"] = result
        row.legs = legs_now
        results = [leg.get("result") for leg in legs_now]
        if "lost" in results:
            row.profit, row.settled_at = -1.0, now
            changed += 1
        elif all(r in ("won", "void") for r in results):
            live = [leg for leg in legs_now if leg.get("result") == "won"]
            if not live:
                row.void, row.settled_at = "todas as pernas anuladas", now
            else:
                row.profit = round(math.prod(leg["odd"] for leg in live) - 1, 4)
                row.settled_at = now
            changed += 1
    db.commit()
    return changed


def run(db: Session, now: datetime) -> str:
    frozen = freeze(db, now)
    settled = settle(db, now)
    return f"{frozen} múltiplas registradas, {settled} liquidadas"


def _names(db: Session, combo: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for leg in combo:
        match = db.get(Match, leg["match_id"])
        home = db.get(Team, match.home_team_id) if match else None
        away = db.get(Team, match.away_team_id) if match else None
        out.append({**leg, "home": home.name if home else "", "away": away.name if away else ""})
    return out


def _value(item: dict[str, Any]) -> dict[str, Any]:
    """Odd justa pelo modelo (1 ÷ chance combinada) e valor esperado (chance × odd − 1)."""
    prob = item["model_prob"]
    return {**item, "fair_odd": round(1 / prob, 2) if prob > 0 else None, "value": round(prob * item["odd"] - 1, 4)}


def view(db: Session, now: datetime) -> dict[str, Any]:
    """Prévias (ainda não congeladas), múltiplas registradas e a avaliação por família."""
    previews = []
    for family, name in FAMILIES.items():
        if family not in ACTIVE:
            continue
        combo = best_combo(legs(db, family, now, _used(db, family, now)))
        if combo:
            previews.append(_value({"family": family, "name": name, "legs": _names(db, combo), **_summary(combo)}))
    rows = list(db.scalars(select(MultipleEntry).order_by(MultipleEntry.first_kickoff.desc()).limit(200)))
    entries = [
        _value(
            {
                "id": row.id,
                "family": row.family,
                "name": FAMILIES.get(row.family, row.family),
                "decided_at": as_utc(row.decided_at).isoformat(),
                "first_kickoff": as_utc(row.first_kickoff).isoformat(),
                "legs": _names(db, row.legs),
                "odd": row.odd,
                "model_prob": row.model_prob,
                "market_prob": row.market_prob,
                "profit": row.profit,
                "void": row.void,
                "status": "void" if row.void else ("settled" if row.settled_at else "pending"),
            }
        )
        for row in rows
    ]
    evaluation = []
    for family, name in FAMILIES.items():
        done = [r for r in rows if r.family == family and r.profit is not None]
        mine = [r for r in rows if r.family == family]
        wins = sum(1 for r in done if (r.profit or 0) > 0)
        evaluation.append(
            {
                "family": family,
                "name": name,
                "entries": len(mine),
                "settled": len(done),
                "wins": wins,
                "hit_rate": round(wins / len(done), 3) if done else None,
                "model_prob": round(sum(r.model_prob for r in done) / len(done), 3) if done else None,
                "market_prob": round(sum(r.market_prob for r in done) / len(done), 3) if done else None,
                "avg_odd": round(sum(r.odd for r in done) / len(done), 2) if done else None,
                "profit": round(sum(r.profit or 0 for r in done), 2) if done else None,
                "roi": round(sum(r.profit or 0 for r in done) / len(done), 4) if done else None,
            }
        )
    return {"previews": previews, "entries": entries, "evaluation": evaluation}
