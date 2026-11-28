"""Múltiplas pré-live (gols, vitória, escanteios): as mais prováveis pelo modelo, com 2 ou 3 jogos próximos no horário.

Pedido do usuário em 28/11/2026 ("até 3 jogos seguros, próximos dos horários, para validar múltiplas"). Não existe
múltipla segura: três pernas de 75% dão 42% juntas, e a margem da casa se multiplica (~5% por perna vira ~15% na
múltipla). Por isso a tela mostra a chance combinada do modelo e a da casa sem margem, e o registro mede se elas se
pagam. Estudo: fora da banca, do Agente de Risco e do N; sem notificação (regra 5: nada que empurre a apostar).

Regra (fixa no código):
- pernas de jogos diferentes, com apito dentro de 3 h a partir do primeiro;
- gols: mais de 1,5 ou mais de 2,5 no jogo; vitória: mandante ou visitante (1x2); escanteios: mais de X no jogo;
- em cada perna, chance do modelo (com a correção de calibração em vigor) de 70%+, odd 1,15–1,70 e modelo não abaixo
  da casa sem margem; uma perna por jogo (a mais provável);
- em cada família, a combinação de 3 jogos (senão 2) com a maior chance combinada do modelo e odd total 1,40+;
- congelada 70 min antes do primeiro apito, na foto antecipada de odds; antes disso, só prévia;
- perde quando uma perna perde; ganha quando todas ganham; perna anulada (jogo cancelado, prorrogação) sai da conta.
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
MIN_LEG_PROB = 0.70
LEG_ODDS = (1.15, 1.70)
MIN_TOTAL_ODD = 1.40
WINDOW = timedelta(hours=3)
HORIZON = timedelta(hours=24)
FREEZE_BEFORE = timedelta(minutes=70)
SETTLE_AFTER = timedelta(hours=3)
SETTLE_AFTER_FINAL = timedelta(minutes=15)
GIVE_UP_AFTER = timedelta(days=7)
SOURCE = "api_football_early"


def _leg_options(db: Session, match: Match, family: str, shifts: dict[str, float]) -> list[dict[str, Any]]:
    keys: tuple[str, ...] = ("corners",) if family == "corners" else ()
    found = prelive_journal.candidates(db, match.id, SOURCE, keys=keys)
    market = {"goals": "goals_ou", "wins": "goals_1x2", "corners": "corners"}[family]
    if market not in found:
        return []
    book, raw = found[market]
    out = []
    for p in calibration.adjust(market, raw, shifts.get(market, 0.0)):
        if family == "goals" and not (p["side"] == "over" and p["line"] in (1.5, 2.5)):
            continue
        if family == "wins" and p["side"] not in ("home", "away"):
            continue
        if family == "corners" and not (p["side"] == "over" and float(p["line"]) % 1 == 0.5):
            continue
        odd = p["odd"]
        if odd is None or not (LEG_ODDS[0] <= odd <= LEG_ODDS[1]):
            continue
        if p["model"] < MIN_LEG_PROB or p["model"] < p["market_prob"]:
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
    shifts = calibration.shifts(db)
    games = db.scalars(
        select(Match).where(Match.status == "scheduled", Match.kickoff_utc > now, Match.kickoff_utc <= now + HORIZON)
    ).all()
    out = []
    for match in games:
        if match.id in exclude:
            continue
        options = _leg_options(db, match, family, shifts)
        if options:
            out.append(max(options, key=lambda o: o["model"]))
    out.sort(key=lambda o: o["kickoff"])
    return out


def best_combo(options: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """3 jogos (senão 2) dentro de 3 h, com a maior chance combinada do modelo e odd total de 1,40+."""
    for size in (3, 2):
        best: tuple[float, list[dict[str, Any]]] | None = None
        for i, first in enumerate(options):
            start = datetime.fromisoformat(first["kickoff"])
            window = [o for o in options[i:] if datetime.fromisoformat(o["kickoff"]) <= start + WINDOW]
            window = sorted(window, key=lambda o: -o["model"])[:8]
            for combo in itertools.combinations(window, size):
                if first not in combo:
                    continue
                if math.prod(o["odd"] for o in combo) < MIN_TOTAL_ODD:
                    continue
                prob = math.prod(o["model"] for o in combo)
                if best is None or prob > best[0]:
                    best = (prob, sorted(combo, key=lambda o: o["kickoff"]))
        if best is not None:
            return best[1]
    return None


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
    added = 0
    for family in FAMILIES:
        combo = best_combo(legs(db, family, now, _used(db, family, now)))
        if combo is None:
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


def view(db: Session, now: datetime) -> dict[str, Any]:
    """Prévias (ainda não congeladas), múltiplas registradas e a avaliação por família."""
    previews = []
    for family, name in FAMILIES.items():
        combo = best_combo(legs(db, family, now, _used(db, family, now)))
        if combo:
            previews.append({"family": family, "name": name, "legs": _names(db, combo), **_summary(combo)})
    rows = list(db.scalars(select(MultipleEntry).order_by(MultipleEntry.first_kickoff.desc()).limit(200)))
    entries = [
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
