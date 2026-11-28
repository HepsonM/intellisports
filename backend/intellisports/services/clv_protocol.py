"""Pré-registro: CLV do valor contra a Pinnacle decidido 24 a 48 h antes do apito.

Pedido do usuário em 28/11/2026. Nos estudos de valor das linhas, a decisão fica 1 a 4 h antes do apito e o
"fechamento" a 1 h: nesse intervalo a casa quase não mexe, e o CLV fica em zero. Aqui a decisão é bem antes, quando a
linha ainda pode andar. A pergunta: quando o modelo vê valor contra a Pinnacle 24 a 48 h antes, a odd da Pinnacle cai
até 1 h antes do apito? CLV positivo e consistente é o sinal mais forte de que o modelo sabe algo que o mercado ainda
não precificou (o lucro de 300 entradas ainda é quase todo ruído).

Regra congelada no registro (hash):
- jogos com apito depois do registro, com a foto antecipada de odds tirada entre 48 e 24 h antes do apito; decisão
  na primeira foto dentro da janela, uma vez por jogo;
- só Pinnacle; todos os mercados que ela precifica nas linhas e na matriz dos dois times, menos os em calibração;
  chance do modelo com a correção de calibração em vigor na hora;
- em cada mercado, o lado com valor (+5 pts sobre a Pinnacle sem margem, odd 1,40–5,00) de maior diferença;
- CLV = odd tomada × chance sem margem da Pinnacle na foto de 1 h antes, mesma linha e lado − 1;
- aprovação: CLV médio > 0 com teste t unilateral p < 0,05 em 300 entradas com fechamento; lucro só descritivo;
- regra de parada: 300 entradas com fechamento, ou 31/05/2027 (inconclusivo).
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.evaluation import stats
from intellisports.models import LiveSnapshot, Match, PrematchOdds, ProtocolRegistration, User, as_utc
from intellisports.services import calibration, lines, notifications, prelive_journal
from intellisports.services.observation import ObservationError, protocol_hash

KEY = "clv_early_pinnacle_v1"
BOOK = "pinnacle"
WINDOW = (timedelta(hours=24), timedelta(hours=48))
DECISION_SOURCE = "api_football_early"
CLOSING_SOURCE = "api_football"
TARGET = 300
ALPHA = 0.05
DEADLINE = datetime(2027, 5, 31, 23, 59, tzinfo=UTC)
SETTLE_AFTER = timedelta(hours=3)
SETTLE_AFTER_FINAL = timedelta(minutes=15)
GIVE_UP_AFTER = timedelta(days=7)

PROTOCOL: dict[str, Any] = {
    "key": KEY,
    "version": 1,
    "counts_in_n": True,
    "name": "CLV do valor contra a Pinnacle, decidido 24 a 48 h antes",
    "hypothesis": (
        "Quando o modelo vê valor contra a Pinnacle 24 a 48 h antes do apito, a odd da Pinnacle cai até 1 h antes "
        "(CLV médio > 0): o modelo sabe algo que o mercado ainda não precificou."
    ),
    "decision": (
        "Primeira foto antecipada de odds tirada entre 48 e 24 h antes do apito; jogos com apito depois do registro; "
        "uma decisão por jogo."
    ),
    "markets": (
        "Só Pinnacle; todos os mercados que ela precifica nas linhas e na matriz dos dois times, menos os em "
        "calibração; chance do modelo com a correção de calibração em vigor."
    ),
    "rule": "Em cada mercado, o lado com +5 pts sobre a Pinnacle sem margem e odd 1,40–5,00, o de maior diferença.",
    "clv": "Odd tomada × chance sem margem da Pinnacle na foto de 1 h antes (mesma linha e lado) − 1.",
    "criterion": f"CLV médio > 0 com teste t unilateral p < {ALPHA:.2f}; lucro só descritivo.",
    "stop_rule": f"{TARGET} entradas com fechamento; sem isso até {DEADLINE.date().isoformat()}, inconclusivo.",
    "visibility": "Cada entrada mostra o resultado ao liquidar; o total fica guardado até a regra de parada.",
    "deadline": DEADLINE.date().isoformat(),
}


def registration(db: Session, user_id: uuid.UUID) -> ProtocolRegistration | None:
    return db.scalar(
        select(ProtocolRegistration).where(ProtocolRegistration.user_id == user_id, ProtocolRegistration.key == KEY)
    )


def register(db: Session, user: User, now: datetime) -> ProtocolRegistration:
    if registration(db, user.id) is not None:
        raise ObservationError("already_registered", "O protocolo do CLV 24 a 48 h antes já foi registrado.")
    reg = ProtocolRegistration(
        user_id=user.id,
        key=KEY,
        registered_at=now,
        protocol=PROTOCOL,
        protocol_hash=protocol_hash(PROTOCOL),
        result={"decided": {}, "entries": []},
    )
    db.add(reg)
    notifications.notify(
        db,
        user.id,
        "system",
        "Pré-registro: CLV 24 a 48 h antes",
        f"Resultado com {TARGET} entradas com fechamento. Soma 1 no N.",
        f"/entradas?origem=study&estudo={KEY}&periodo=tudo",
        now,
    )
    db.commit()
    return reg


def _in_window(match: Match, row: PrematchOdds | None, now: datetime) -> bool:
    if row is None:
        return False
    kickoff = as_utc(match.kickoff_utc)
    taken = as_utc(row.captured_at)
    lo, hi = WINDOW
    return kickoff - hi <= taken <= kickoff - lo and kickoff - hi <= now <= kickoff - lo


def freeze(db: Session, reg: ProtocolRegistration, now: datetime) -> int:
    """Decide os jogos cuja foto antecipada está na janela de 24 a 48 h (cada jogo uma vez)."""
    state: dict[str, Any] = dict(reg.result or {})
    decided: dict[str, Any] = dict(state.get("decided") or {})
    entries = [dict(e) for e in state.get("entries") or []]
    lo, hi = WINDOW
    games = db.scalars(
        select(Match).where(
            Match.status == "scheduled",
            Match.kickoff_utc > max(now + lo, as_utc(reg.registered_at)),
            Match.kickoff_utc <= now + hi,
        )
    ).all()
    shifts = calibration.shifts(db)
    count = 0
    for match in games:
        if str(match.id) in decided:
            continue
        row = db.get(PrematchOdds, (match.id, DECISION_SOURCE))
        if not _in_window(match, row, now):
            continue
        picked = []
        for key, (book, raw) in prelive_journal.candidates(
            db, match.id, DECISION_SOURCE, keys=tuple(lines.MARKETS)
        ).items():
            if book != BOOK or key in prelive_journal.CALIBRATING:
                continue
            options = [p for p in calibration.adjust(key, raw, shifts.get(key, 0.0)) if p["value"]]
            if not options:
                continue
            best = max(options, key=lambda p: p["edge"])
            picked.append(
                {
                    "match_id": match.id,
                    "market": key,
                    "line": best["line"],
                    "side": best["side"],
                    "selection_label": best["selection_label"],
                    "odd": best["odd"],
                    "model": best["model"],
                    "market_prob": best["market_prob"],
                    "edge": best["edge"],
                    "kickoff": as_utc(match.kickoff_utc).isoformat(),
                    "decided_at": now.isoformat(),
                    "price_at": as_utc(row.captured_at).isoformat() if row else None,
                }
            )
        decided[str(match.id)] = [e["market"] for e in picked]
        entries.extend(picked)
        count += 1
    if count:
        reg.result = {**state, "decided": decided, "entries": entries}
        db.commit()
    return count


def _last_snapshot(db: Session, match_id: int) -> LiveSnapshot | None:
    return db.scalars(
        select(LiveSnapshot)
        .where(LiveSnapshot.match_id == match_id, LiveSnapshot.source == "api_football")
        .order_by(LiveSnapshot.captured_at.desc())
        .limit(1)
    ).first()


def _closing(db: Session, entry: dict[str, Any]) -> tuple[float, float] | None:
    """(odd, chance sem margem) da Pinnacle na foto de 1 h antes, na mesma linha e lado."""
    found = prelive_journal.candidates(db, entry["match_id"], CLOSING_SOURCE, keys=tuple(lines.MARKETS))
    book, picks = found.get(entry["market"], (None, []))
    if book != BOOK:
        return None
    for p in picks:
        if p["side"] == entry["side"] and p["line"] == entry["line"]:
            return float(p["odd"]), float(p["market_prob"])
    return None


def settle(db: Session, reg: ProtocolRegistration, now: datetime) -> int:
    state: dict[str, Any] = dict(reg.result or {})
    entries = [dict(e) for e in state.get("entries") or []]
    changed = 0
    for entry in entries:
        if "profit" in entry or entry.get("void"):
            continue
        match = db.get(Match, entry["match_id"])
        kickoff = datetime.fromisoformat(entry["kickoff"])
        if match is None or match.status in ("cancelled", "postponed"):
            entry["void"] = "jogo cancelado ou adiado"
            changed += 1
            continue
        snap = _last_snapshot(db, match.id)
        final = snap is not None and snap.status in ("FT", "AET", "PEN")
        if match.status != "finished" and not final:
            if now > kickoff + GIVE_UP_AFTER:
                entry["void"] = "sem resultado em 7 dias"
                changed += 1
            continue
        if snap is not None and snap.status in ("AET", "PEN"):
            entry["void"] = "prorrogação: a casa liquida nos 90 minutos"
            changed += 1
            continue
        ready = (
            now >= as_utc(snap.captured_at) + SETTLE_AFTER_FINAL
            if snap is not None and snap.status == "FT"
            else now >= kickoff + SETTLE_AFTER
        )
        if not ready:
            continue
        profit = calibration.profit(
            db, match, entry["market"], float(entry["line"] or 0.0), entry["side"], entry["odd"]
        )
        if profit is None:
            if now > kickoff + GIVE_UP_AFTER:
                entry["void"] = "sem resultado em 7 dias"
                changed += 1
            continue
        entry["profit"] = round(profit, 4)
        closing = _closing(db, entry)
        if closing is not None:
            entry["closing_odd"], entry["closing_prob"] = closing
            entry["clv"] = round(entry["odd"] * closing[1] - 1, 4)
            entry["clv_raw"] = round(entry["odd"] / closing[0] - 1, 4)
        changed += 1
    if changed:
        reg.result = {**state, "entries": entries}
        db.commit()
    return changed


def evaluate(entries: list[dict[str, Any]], complete: bool) -> dict[str, Any]:
    with_clv = [e for e in entries if e.get("clv") is not None]
    clvs = np.array([e["clv"] for e in with_clv], dtype=float)
    profits = np.array([e["profit"] for e in entries if "profit" in e], dtype=float)
    tested = stats.mean_test(clvs) if len(clvs) >= 3 else None
    verdict = "inconclusive"
    if complete:
        verdict = "approved" if tested is not None and tested[1] < ALPHA and clvs.mean() > 0 else "rejected"
    return {
        "entries": len(with_clv),
        "clv": round(float(clvs.mean()), 4) if len(clvs) else None,
        "clv_raw": round(float(np.mean([e["clv_raw"] for e in with_clv])), 4) if with_clv else None,
        "p_value": round(tested[1], 4) if tested else None,
        "roi": round(float(profits.mean()), 4) if len(profits) else None,
        "verdict": verdict,
    }


def run(db: Session, now: datetime) -> str:
    regs = db.scalars(
        select(ProtocolRegistration).where(ProtocolRegistration.key == KEY, ProtocolRegistration.finished_at.is_(None))
    ).all()
    if not regs:
        return "protocolo não registrado"
    frozen = settled = 0
    for reg in regs:
        frozen += freeze(db, reg, now)
        settled += settle(db, reg, now)
        state = reg.result or {}
        done = [e for e in state.get("entries") or [] if e.get("clv") is not None and "profit" in e]
        if len(done) >= TARGET or now > DEADLINE:
            final = evaluate(done[:TARGET], complete=len(done) >= TARGET)
            reg.result, reg.finished_at = {**state, "final": final}, now
            db.commit()
    return f"{frozen} jogos decididos, {settled} entradas liquidadas"


def section(db: Session, user_id: uuid.UUID, now: datetime) -> dict[str, Any]:
    """Andamento (sem o total, guardado até a regra de parada); o resultado congelado depois dela."""
    reg = registration(db, user_id)
    if reg is None:
        return {"registered": False, "protocol": PROTOCOL}
    state = reg.result or {}
    entries = state.get("entries") or []
    out: dict[str, Any] = {
        "registered": True,
        "registered_at": as_utc(reg.registered_at).isoformat(),
        "protocol": reg.protocol,
        "protocol_hash": reg.protocol_hash,
        "games": len(state.get("decided") or {}),
        "collected": sum(1 for e in entries if e.get("clv") is not None and "profit" in e),
        "pending": sum(1 for e in entries if "profit" not in e and not e.get("void")),
        "target": TARGET,
        "ready": reg.finished_at is not None,
    }
    if reg.finished_at is not None:
        out["final"] = state.get("final")
    return out
