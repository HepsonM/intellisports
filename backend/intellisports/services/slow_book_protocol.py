"""Pré-registro: casa lenta contra a Pinnacle, daqui para frente, em todos os mercados com preço da Pinnacle.

No histórico (estratégia 4, temporadas reservadas 2023/24–2025/26), a melhor odd entre casas grandes 2% acima da chance
justa da Pinnacle da mesma foto teve CLV de +1,77% contra o fechamento da Pinnacle (p < 10⁻⁷) no 1X2, mas foi
reprovada no Sharpe deflacionado. Este estudo repete a regra daqui para frente, em todos os mercados que a Pinnacle
precifica nas odds antecipadas da API-Football (inclusive escanteios e cartões, que não têm odds históricas).

Regra congelada no registro (hash):
- jogos com apito depois do registro; decisão na primeira foto antecipada (até 48 h antes), uma vez por jogo;
- em cada mercado com preço completo da Pinnacle e de pelo menos uma casa nomeada (Bet365, William Hill, BetVictor):
  chance justa da Pinnacle (margem tirada proporcionalmente) × melhor odd das nomeadas − 1 ≥ 2%, odd 1,40–5,00; o lado
  e a linha de maior valor; uma entrada por mercado por jogo;
- CLV = odd tomada × chance justa da Pinnacle na foto de 1 h antes (mesma linha e lado) − 1;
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
from intellisports.services import calibration, notifications, odds_math
from intellisports.services.leagues import STUDY_LEAGUES
from intellisports.services.observation import ObservationError, protocol_hash

KEY = "slow_book_pinnacle_v1"
SHARP = "pinnacle"
NAMED = ("bet365", "william hill", "betvictor")
MIN_EDGE = 0.02
ODDS = (1.40, 5.00)
HORIZON = timedelta(hours=48)
DECISION_SOURCE = "api_football_early"
CLOSING_SOURCE = "api_football"
TARGET = 300
ALPHA = 0.05
DEADLINE = datetime(2027, 5, 31, 23, 59, tzinfo=UTC)
SETTLE_AFTER = timedelta(hours=3)
SETTLE_AFTER_FINAL = timedelta(minutes=15)
GIVE_UP_AFTER = timedelta(days=7)

# Chave nas odds pré-jogo → (mercado, tipo): "ou" (mais/menos por linha), "ah" (handicap por linha), "1x2".
BOOK_MARKETS: dict[str, tuple[str, str]] = {
    "goals_1x2_books": ("goals_1x2", "1x2"),
    "goals_ou_books": ("goals_ou", "ou"),
    "goals_ah_books": ("goals_ah", "ah"),
    "home_goals_books": ("home_goals", "ou"),
    "away_goals_books": ("away_goals", "ou"),
    "corners_books": ("corners", "ou"),
    "home_corners_books": ("home_corners", "ou"),
    "away_corners_books": ("away_corners", "ou"),
    "corners_ah_books": ("corners_ah", "ah"),
    "cards_lines": ("cards", "ou"),
    "cards_ah_books": ("cards_ah", "ah"),
}
SIDES = {"ou": ("over", "under"), "ah": ("home", "away"), "1x2": ("home", "draw", "away")}

PROTOCOL: dict[str, Any] = {
    "key": KEY,
    "version": 1,
    "counts_in_n": True,
    "name": "Casa lenta contra a Pinnacle, daqui para frente (todos os mercados)",
    "hypothesis": (
        "A melhor odd entre Bet365, William Hill e BetVictor que paga 2% ou mais acima da chance justa da Pinnacle na "
        "mesma foto antecipada tem CLV positivo contra a Pinnacle 1 h antes do apito, em todos os mercados que a "
        "Pinnacle precifica (resultado, gols, handicap, escanteios, cartões): as casas comuns demoram a copiar a casa "
        "afiada. Replica daqui para frente a estratégia 4 (CLV +1,77% no 1X2 nas temporadas reservadas)."
    ),
    "decision": (
        "Primeira foto antecipada até 48 h antes do apito; jogos com apito depois do registro; uma vez por jogo."
    ),
    "rule": (
        "Em cada mercado com preço completo da Pinnacle e de uma casa nomeada: chance justa da Pinnacle × melhor odd "
        "das nomeadas − 1 ≥ 2%, odd 1,40–5,00; o lado e a linha de maior valor; uma entrada por mercado por jogo."
    ),
    "clv": "Odd tomada × chance justa da Pinnacle na foto de 1 h antes (mesma linha e lado) − 1.",
    "criterion": f"CLV médio > 0 com teste t unilateral p < {ALPHA:.2f}; lucro só descritivo.",
    "stop_rule": f"{TARGET} entradas com fechamento; sem isso até {DEADLINE.date().isoformat()}, inconclusivo.",
    "deadline": DEADLINE.date().isoformat(),
}


def registration(db: Session, user_id: uuid.UUID) -> ProtocolRegistration | None:
    return db.scalar(
        select(ProtocolRegistration).where(ProtocolRegistration.user_id == user_id, ProtocolRegistration.key == KEY)
    )


def register(db: Session, user: User, now: datetime) -> ProtocolRegistration:
    if registration(db, user.id) is not None:
        raise ObservationError("already_registered", "O protocolo da casa lenta já foi registrado.")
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
        db, user.id, "system", "Pré-registro: casa lenta contra a Pinnacle",
        f"Resultado com {TARGET} entradas com fechamento. Soma 1 no N.",
        f"/entradas?origem=study&estudo={KEY}&periodo=tudo", now,
    )  # fmt: skip
    db.commit()
    return reg


def _label(kind: str, line: float | None, side: str) -> str:
    if kind == "1x2":
        return {"home": "Mandante", "draw": "Empate", "away": "Visitante"}[side]
    if kind == "ah":
        value = float(line or 0.0)
        shown = value if side == "home" else -value
        text = f"{shown:+g}".replace(".", ",") if shown else "0"
        return f"{'Mandante' if side == 'home' else 'Visitante'} {text}"
    return f"{'Mais' if side == 'over' else 'Menos'} de {f'{float(line or 0):g}'.replace('.', ',')}"


def _quotes(books: dict[str, Any], kind: str) -> dict[float | None, dict[str, dict[str, float]]]:
    """linha → casa → {lado: odd}, só com mercados completos."""
    out: dict[float | None, dict[str, dict[str, float]]] = {}
    for book, data in books.items():
        if kind == "1x2":
            if set(data) == set(SIDES["1x2"]):
                out.setdefault(None, {})[book] = data
            continue
        for key, prices in (data or {}).items():
            if set(prices) == set(SIDES[kind]):
                out.setdefault(float(key), {})[book] = prices
    return out


def options(prices: dict[str, Any]) -> list[dict[str, Any]]:
    """Todas as entradas possíveis de uma foto: mercado, linha, lado, melhor odd nomeada, chance justa da Pinnacle."""
    out = []
    for book_key, (market, kind) in BOOK_MARKETS.items():
        books = prices.get(book_key) or {}
        if book_key == "cards_lines":
            books = books if isinstance(books, dict) else {}
        for line, by_book in _quotes(books, kind).items():
            sharp = by_book.get(SHARP)
            named = {b: q for b, q in by_book.items() if b in NAMED}
            if not sharp or not named:
                continue
            sides = SIDES[kind]
            fair = odds_math.fair_probabilities([sharp[s] for s in sides])
            for side, prob in zip(sides, fair, strict=True):
                book, odd = max(((b, q[side]) for b, q in named.items()), key=lambda bq: bq[1])
                out.append(
                    {
                        "market": market,
                        "kind": kind,
                        "line": line,
                        "side": side,
                        "selection_label": _label(kind, line, side),
                        "odd": float(odd),
                        "book": book,
                        "sharp_prob": round(float(prob), 4),
                        "edge": round(float(odd) * float(prob) - 1, 4),
                    }
                )
    return out


def picks(prices: dict[str, Any]) -> list[dict[str, Any]]:
    """Uma entrada por mercado: o lado e a linha de maior valor que passam na regra."""
    best: dict[str, dict[str, Any]] = {}
    for o in options(prices):
        if o["edge"] < MIN_EDGE or not ODDS[0] <= o["odd"] <= ODDS[1]:
            continue
        if o["market"] not in best or o["edge"] > best[o["market"]]["edge"]:
            best[o["market"]] = o
    return list(best.values())


def freeze(db: Session, reg: ProtocolRegistration, now: datetime) -> int:
    state: dict[str, Any] = dict(reg.result or {})
    decided: dict[str, Any] = dict(state.get("decided") or {})
    entries = [dict(e) for e in state.get("entries") or []]
    games = db.scalars(
        select(Match).where(
            Match.status == "scheduled",
            Match.league.in_(STUDY_LEAGUES),
            Match.kickoff_utc > max(now, as_utc(reg.registered_at)),
            Match.kickoff_utc <= now + HORIZON,
        )
    ).all()
    count = 0
    for match in games:
        if str(match.id) in decided:
            continue
        row = db.get(PrematchOdds, (match.id, DECISION_SOURCE))
        if row is None or as_utc(row.captured_at) < as_utc(reg.registered_at):
            continue
        chosen = picks(row.prices or {})
        for p in chosen:
            entries.append(
                {
                    **p,
                    "match_id": match.id,
                    "kickoff": as_utc(match.kickoff_utc).isoformat(),
                    "decided_at": now.isoformat(),
                    "price_at": as_utc(row.captured_at).isoformat(),
                }
            )
        decided[str(match.id)] = [p["market"] for p in chosen]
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
    row = db.get(PrematchOdds, (entry["match_id"], CLOSING_SOURCE))
    if row is None:
        return None
    for o in options(row.prices or {}):
        if o["market"] == entry["market"] and o["line"] == entry["line"] and o["side"] == entry["side"]:
            sharp = ((row.prices or {}).get(_book_key(entry["market"])) or {}).get(SHARP)
            return (_sharp_odd(sharp, entry), o["sharp_prob"]) if sharp else None
    return None


def _book_key(market: str) -> str:
    return next(k for k, (m, _) in BOOK_MARKETS.items() if m == market)


def _sharp_odd(sharp: dict[str, Any], entry: dict[str, Any]) -> float:
    if entry["kind"] == "1x2":
        return float(sharp[entry["side"]])
    return float(sharp[f"{float(entry['line']):g}"][entry["side"]])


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
        line = float(entry["line"]) if entry["line"] is not None else 0.0
        profit = calibration.profit(db, match, entry["market"], line, entry["side"], entry["odd"])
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
            reg.result, reg.finished_at = {**state, "final": evaluate(done[:TARGET], len(done) >= TARGET)}, now
            db.commit()
    return f"{frozen} jogos decididos, {settled} entradas liquidadas"


def section(db: Session, user_id: uuid.UUID, now: datetime) -> dict[str, Any]:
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
