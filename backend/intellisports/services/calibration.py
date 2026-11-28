"""Calibração contínua dos modelos de linhas: registro de previsões, liquidação, correção e situação por mercado.

Pedido do usuário em 28/11/2026 ("essa calibração não pode ser toda hora?"). Regras, para não perseguir ruído nem
olhar o futuro:

- **Registro:** em cada jogo, no momento da decisão do diário pré-live (até 70 min antes do apito, na foto antecipada),
  a chance do modelo e a da casa sem margem em cada linha com preço, de todos os mercados. Lado canônico por linha
  (mais, mandante, sim; no 1x2 e na dupla chance, todos os lados).
- **Liquidação:** depois do jogo, a fração ganha e a perdida do lado (devolução e meia aposta contam certo).
- **Correção:** uma vez por dia, para cada mercado com 300+ previsões liquidadas, um deslocamento no logit da chance do
  modelo (o que iguala a média prevista à real), ajustado nas 2.000 mais recentes, só com jogos já encerrados. A
  correção vale dali para frente, nas chances do quadro de valor e do diário; cada ajuste fica gravado.
- **Situação:** "amostra pequena" (menos de 300), "calibrado" (erro médio dentro de 2 erros-padrão ou abaixo de 1
  ponto) ou "corrigido" (a correção está sendo aplicada).

O modelo continua sem provar valor contra a casa: calibração boa quer dizer que as chances batem com a realidade,
não que batem a casa. Essa comparação (Brier do modelo × da casa) também fica na tela.
"""

import math
from datetime import datetime, timedelta
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.evaluation import settlement
from intellisports.models import CalibrationShift, LiveSnapshot, Match, PredictionLog, as_utc

MIN_SAMPLES = 300
WINDOW = 2000
SETTLE_AFTER = timedelta(hours=3)
SETTLE_AFTER_FINAL = timedelta(minutes=15)
GIVE_UP_AFTER = timedelta(days=7)
MAX_SHIFT = 1.0  # deslocamento máximo no logit (de 50% vai a no máximo ~73%): correção, não outro modelo


def _kind(market: str) -> str:
    from intellisports.services import grid_lines

    return grid_lines.GRID_MARKETS[market].kind if market in grid_lines.GRID_MARKETS else "ou"


def canonical(market: str, side: str) -> bool:
    kind = _kind(market)
    if kind in ("1x2", "dc"):
        return True
    return side == {"ou": "over", "ah": "home", "btts": "yes"}[kind]


def two_sided(market: str) -> bool:
    return _kind(market) in ("ou", "ah", "btts")


# --- Correção ------------------------------------------------------------------------------------------------------


def _logit(p: float) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def _sigmoid(z: float) -> float:
    return 1 / (1 + math.exp(-z))


def shifts(db: Session) -> dict[str, float]:
    """A correção em vigor de cada mercado (o ajuste mais recente)."""
    out: dict[str, float] = {}
    for row in db.scalars(select(CalibrationShift).order_by(CalibrationShift.fitted_at)):
        out[row.market] = row.shift
    return out


def adjust(market: str, picks: list[dict[str, Any]], shift: float) -> list[dict[str, Any]]:
    """Aplica a correção às chances do modelo (mercados de dois lados): o lado canônico desloca no logit e o outro
    lado é o complemento. Refaz odd justa, diferença e valor com as mesmas regras."""
    from intellisports.services import lines

    if not shift or not two_sided(market):
        return picks
    out = []
    for p in picks:
        base = p["model"] if canonical(market, p["side"]) else 1 - p["model"]
        fixed = _sigmoid(_logit(base) + shift)
        model = fixed if canonical(market, p["side"]) else 1 - fixed
        edge = model - p["market_prob"]
        out.append(
            {
                **p,
                "model": round(model, 4),
                "fair_odd": round(1 / model, 2) if model > 0.01 else None,
                "edge": round(edge, 4),
                "value": bool(
                    p["odd"] is not None
                    and edge >= lines.VALUE_EDGE
                    and lines.ODDS_RANGE[0] <= p["odd"] <= lines.ODDS_RANGE[1]
                ),
                "calibration_shift": round(shift, 3),
            }
        )
    return out


# --- Registro e liquidação -----------------------------------------------------------------------------------------


def log_match(db: Session, match: Match, source: str, now: datetime) -> int:
    """Grava as previsões do jogo (uma vez por jogo) com o preço da foto de decisão. Devolve quantas gravou."""
    from intellisports.services import lines, prelive_journal

    if db.scalar(select(PredictionLog.id).where(PredictionLog.match_id == match.id).limit(1)) is not None:
        return 0
    added = 0
    for key, (book, found) in prelive_journal.candidates(db, match.id, source, keys=tuple(lines.MARKETS)).items():
        for p in found:
            if not canonical(key, p["side"]):
                continue
            db.add(
                PredictionLog(
                    match_id=match.id,
                    market=key,
                    line=float(p["line"] or 0.0),
                    side=p["side"],
                    model=float(p["model"]),
                    market_prob=float(p["market_prob"]),
                    book=book,
                    kickoff=as_utc(match.kickoff_utc),
                    logged_at=now,
                )
            )
            added += 1
    return added


def grid_final(db: Session, match_id: int) -> LiveSnapshot | None:
    """Foto final do ao vivo (FT, AET ou PEN): o jogo acabou mesmo antes de o calendário saber."""
    last = _last_snapshot(db, match_id)
    return last if last is not None and last.status in ("FT", "AET", "PEN") else None


def _last_snapshot(db: Session, match_id: int) -> LiveSnapshot | None:
    return db.scalars(
        select(LiveSnapshot)
        .where(LiveSnapshot.match_id == match_id, LiveSnapshot.source == "api_football")
        .order_by(LiveSnapshot.captured_at.desc())
        .limit(1)
    ).first()


def profit(db: Session, match: Match, market: str, line: float, side: str, odd: float) -> float | None:
    """Lucro de 1 unidade como a casa liquida, ou None sem o resultado."""
    from intellisports.services import grid_lines, lines
    from intellisports.services import line_value_protocol as lvp

    if market in grid_lines.GRID_MARKETS:
        gm = grid_lines.GRID_MARKETS[market]
        counts = grid_lines.actual_counts(db, match, gm.base)
        if counts is None:
            return None
        return grid_lines.profit(gm, line if gm.kind in ("ah", "ou") else None, side, odd, *counts)
    spec = lines.MARKETS[market]
    if spec.side is not None:
        counts = grid_lines.actual_counts(db, match, market.split("_", 1)[1])
        if counts is None:
            return None
        total = counts[0] if spec.side == "home" else counts[1]
    else:
        found = lvp._total(db, match, market)
        if found is None:
            return None
        total = found
    return settlement.profit("ou", line, side, odd, total, 0)


def won_lost(db: Session, match: Match, market: str, line: float, side: str) -> tuple[float, float] | None:
    """Fração ganha e perdida (com odd 2 o lucro é g − p; com odd 3, 2g − p)."""
    at_two = profit(db, match, market, line, side, 2.0)
    if at_two is None:
        return None
    at_three = profit(db, match, market, line, side, 3.0)
    if at_three is None:
        return None
    won = at_three - at_two
    return won, won - at_two


def settle(db: Session, now: datetime) -> int:
    pending = db.scalars(
        select(PredictionLog).where(PredictionLog.settled_at.is_(None), PredictionLog.void.is_(None))
    ).all()
    by_match: dict[int, list[PredictionLog]] = {}
    for row in pending:
        by_match.setdefault(row.match_id, []).append(row)
    changed = 0
    for match_id, rows in by_match.items():
        match = db.get(Match, match_id)
        kickoff = as_utc(rows[0].kickoff)
        reason = None
        if match is None or match.status in ("cancelled", "postponed"):
            reason = "jogo cancelado ou adiado"
        elif match.status != "finished" and grid_final(db, match_id) is None:
            if now > kickoff + GIVE_UP_AFTER:
                reason = "sem resultado em 7 dias"
            else:
                continue
        snap = _last_snapshot(db, match_id) if reason is None else None
        if reason is None and snap is not None and snap.status in ("AET", "PEN"):
            reason = "prorrogação"
        if reason is None:
            ready = (
                now >= as_utc(snap.captured_at) + SETTLE_AFTER_FINAL
                if snap is not None and snap.status == "FT"
                else now >= kickoff + SETTLE_AFTER
            )
            if not ready:
                continue
        for row in rows:
            if reason is None and match is not None:
                found = won_lost(db, match, row.market, row.line, row.side)
                if found is None:
                    if now > kickoff + GIVE_UP_AFTER:
                        row.void, row.settled_at = "sem resultado em 7 dias", now
                        changed += 1
                    continue
                row.won, row.lost = found
            else:
                row.void = reason
            row.settled_at = now
            changed += 1
    if changed:
        db.commit()
    return changed


# --- Ajuste e situação ---------------------------------------------------------------------------------------------


def _settled(db: Session, market: str) -> list[PredictionLog]:
    rows = db.scalars(
        select(PredictionLog)
        .where(
            PredictionLog.market == market,
            PredictionLog.settled_at.is_not(None),
            PredictionLog.void.is_(None),
        )
        .order_by(PredictionLog.kickoff.desc())
        .limit(WINDOW)
    ).all()
    return [r for r in rows if (r.won or 0) + (r.lost or 0) > 0]


def _stats(rows: list[PredictionLog], shift: float = 0.0) -> dict[str, float]:
    w = np.array([r.won for r in rows], dtype=float)
    lo = np.array([r.lost for r in rows], dtype=float)
    n = w + lo
    real = w / n
    model = np.array([_sigmoid(_logit(r.model) + shift) for r in rows])
    market = np.array([r.market_prob for r in rows])
    return {
        "model_mean": float(model.mean()),
        "real_mean": float(real.mean()),
        "market_mean": float(market.mean()),
        "brier_model": float(np.mean((model - real) ** 2)),
        "brier_market": float(np.mean((market - real) ** 2)),
        "se": float(real.std(ddof=1) / math.sqrt(len(rows))) if len(rows) > 1 else 1.0,
    }


def fit_shift(rows: list[PredictionLog]) -> float:
    """Deslocamento c no logit que maximiza a verossimilhança: Σ g·log σ(z+c) + p·log(1 − σ(z+c)) (Newton)."""
    z = np.array([_logit(r.model) for r in rows])
    w = np.array([r.won for r in rows], dtype=float)
    lo = np.array([r.lost for r in rows], dtype=float)
    c = 0.0
    for _ in range(50):
        p = 1 / (1 + np.exp(-(z + c)))
        grad = float(np.sum(w * (1 - p) - lo * p))
        hess = float(-np.sum((w + lo) * p * (1 - p)))
        if hess == 0:
            break
        step = grad / hess
        c -= step
        if abs(step) < 1e-8:
            break
    return max(-MAX_SHIFT, min(MAX_SHIFT, c))


def fit(db: Session, now: datetime) -> str:
    """Tarefa diária: ajusta a correção dos mercados com amostra suficiente (só previsões já liquidadas)."""
    from intellisports.services import prelive_journal

    done = []
    for market in prelive_journal.all_market_keys():
        rows = _settled(db, market)
        if len(rows) < MIN_SAMPLES:
            continue
        before = _stats(rows)
        calibrated = abs(before["model_mean"] - before["real_mean"]) <= max(2 * before["se"], 0.01)
        shift = 0.0 if calibrated else fit_shift(rows)
        after = _stats(rows, shift)
        db.add(
            CalibrationShift(
                market=market,
                fitted_at=now,
                samples=len(rows),
                shift=shift,
                model_mean=before["model_mean"],
                real_mean=before["real_mean"],
                market_mean=before["market_mean"],
                brier_model=before["brier_model"],
                brier_fixed=after["brier_model"],
                brier_market=before["brier_market"],
            )
        )
        done.append(f"{market} {shift:+.2f}")
    db.commit()
    return f"{len(done)} mercados ajustados" + (": " + ", ".join(done) if done else " (amostra pequena)")


def report(db: Session) -> list[dict[str, Any]]:
    """Situação de cada mercado: registro, liquidadas, médias (modelo, real, casa), Brier e correção em vigor."""
    from intellisports.services import prelive_journal

    current = {}
    for row in db.scalars(select(CalibrationShift).order_by(CalibrationShift.fitted_at)):
        current[row.market] = row
    logged: dict[str, int] = {}
    for (market,) in db.execute(select(PredictionLog.market)):
        logged[market] = logged.get(market, 0) + 1
    out = []
    for market in prelive_journal.all_market_keys():
        rows = _settled(db, market)
        fitted = current.get(market)
        item: dict[str, Any] = {
            "market": market,
            "market_name": prelive_journal.market_name(market),
            "logged": logged.get(market, 0),
            "settled": len(rows),
            "shift": round(fitted.shift, 3) if fitted else 0.0,
            "fitted_at": as_utc(fitted.fitted_at).isoformat() if fitted else None,
        }
        if rows:
            s = _stats(rows)
            item.update({k: round(v, 4) for k, v in s.items()})
        if len(rows) < MIN_SAMPLES:
            item["status"] = "small"
        elif fitted and fitted.shift:
            item["status"] = "corrected"
        else:
            item["status"] = "calibrated"
        out.append(item)
    return out
