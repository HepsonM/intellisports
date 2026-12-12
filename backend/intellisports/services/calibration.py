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

**v2 (30/11/2026):** as primeiras 127 entradas do diário mostraram o modelo exagerando a própria vantagem
(diferenças de 12–20 pontos contra a casa acertaram 28%, com 65% previstos). O deslocamento só corrige a média; a v2
corrige o excesso de confiança: chance final = σ(logit(casa) + c + b · (logit(modelo) − logit(casa))). b < 1 encolhe
a discordância com a casa na medida em que ela não se confirmou. Mercado com 300+ previsões tem c e b próprios; os
outros usam o b da família (cartões, escanteios, gols, chutes) com os mercados dela juntos (c = 0). Família, e não
todos juntos: na primeira medição (46 jogos), gols deu b = 0,00, cartões 0,45 e escanteios 0,91; misturar deixaria
os gols, que têm mais linhas, decidirem por todos. A v1 continua gravada e é a do estudo de CLV 24–48 h, que foi
pré-registrado com ela; diário, múltiplas e telas usam a v2.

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
# Peso da discordância com a casa (v2): 0 = só a casa, 1 = modelo sem encolher. Teto 1 desde 08/12/2026 (decisão do
# usuário): com 300 previsões o ajuste chegou a 1,5 no handicap de cartões e ampliava a diferença contra a Pinnacle
# para 20+ pontos; a calibração só pode encolher a discordância, nunca aumentar.
SLOPE_RANGE = (0.0, 1.0)
# Sem empurrão quando o modelo não acrescenta nada (12/12/2026, decisão do usuário a partir da revisão dos analistas):
# com b no piso, a discordância do modelo vale zero e sobrava só o deslocamento c, que virava uma regra fixa ("sempre
# mais escanteios", c = +0,26 em 165 jogos, p ≈ 0,11) tirada dos dados sem registro. Agora b ≤ 0,05 → c = 0 e b = 0: a
# chance é a da casa, sem diferença, e o mercado sai dos candidatos do diário e das múltiplas até o modelo mostrar peso.
SLOPE_FLOOR = 0.05
POOLED = "_pooled:"  # + família: linha da v2 com o peso dos mercados da família juntos (c = 0)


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
    """A correção v1 em vigor de cada mercado (o ajuste mais recente): a do estudo de CLV 24–48 h."""
    out: dict[str, float] = {}
    for row in db.scalars(
        select(CalibrationShift).where(CalibrationShift.slope.is_(None)).order_by(CalibrationShift.fitted_at)
    ):
        out[row.market] = row.shift
    return out


Correction = tuple[float, float]  # (c, b) da v2


def corrections(db: Session) -> dict[str, Correction]:
    """A correção v2 em vigor de cada mercado, mais a de cada família em `POOLED` + família (o ajuste mais
    recente)."""
    out: dict[str, Correction] = {}
    for row in db.scalars(
        select(CalibrationShift).where(CalibrationShift.slope.is_not(None)).order_by(CalibrationShift.fitted_at)
    ):
        b = min(max(float(row.slope if row.slope is not None else 1.0), SLOPE_RANGE[0]), SLOPE_RANGE[1])  # teto
        out[row.market] = (0.0, 0.0) if b <= SLOPE_FLOOR else (row.shift, b)  # sem peso do modelo: sem empurrão
    return out


def correction_for(market: str, table: dict[str, Correction]) -> Correction:
    """A do mercado; sem amostra própria, o peso da família sem deslocamento; sem nada ainda, nenhuma."""
    from intellisports.domain import markets

    if market in table:
        return table[market]
    family = POOLED + (markets.family_of(market) or "")
    if family in table:
        return 0.0, table[family][1]
    return 0.0, 1.0


def shrink(model: float, market: float, c: float, b: float) -> float:
    """σ(logit(casa) + c + b · (logit(modelo) − logit(casa)))."""
    zm = _logit(market)
    return _sigmoid(zm + c + b * (_logit(model) - zm))


def correct(market: str, picks: list[dict[str, Any]], table: dict[str, Correction]) -> list[dict[str, Any]]:
    """v2: aplica (c, b) às chances do modelo e refaz odd justa, diferença e valor com as mesmas regras.

    Dois lados: o canônico é corrigido e o outro é o complemento. Resultado (três lados): cada lado encolhido com o
    peso b (sem deslocamento, que não tem sentido entre lados diferentes) e normalizado para somar 1. Dupla chance e
    outros: cada lado encolhido com o peso b."""
    from intellisports.services import lines

    c, b = correction_for(market, table)
    if c == 0.0 and b == 1.0:
        return picks
    fixed: dict[int, float] = {}
    if two_sided(market):
        for i, p in enumerate(picks):
            canon = canonical(market, p["side"])
            m = p["model"] if canon else 1 - p["model"]
            k = p["market_prob"] if canon else 1 - p["market_prob"]
            f = shrink(m, k, c, b)
            fixed[i] = f if canon else 1 - f
    elif _kind(market) == "1x2":
        raw = {i: shrink(p["model"], p["market_prob"], 0.0, b) for i, p in enumerate(picks)}
        total = sum(raw.values()) or 1.0
        fixed = {i: v / total for i, v in raw.items()}
    else:
        fixed = {i: shrink(p["model"], p["market_prob"], 0.0, b) for i, p in enumerate(picks)}
    out = []
    for i, p in enumerate(picks):
        model = fixed[i]
        edge = model - p["market_prob"]
        out.append(
            {
                **p,
                "model_raw": p["model"],
                "model": round(model, 4),
                "fair_odd": round(1 / model, 2) if model > 0.01 else None,
                "edge": round(edge, 4),
                "value": bool(
                    p["odd"] is not None
                    and edge >= lines.VALUE_EDGE
                    and lines.ODDS_RANGE[0] <= p["odd"] <= lines.ODDS_RANGE[1]
                ),
                "calibration": {"shift": round(c, 3), "slope": round(b, 3)},
            }
        )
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


def fit_v2(rows: list[PredictionLog], with_shift: bool = True) -> Correction:
    """(c, b) por máxima verossimilhança com a fração ganha e a perdida de cada previsão (L-BFGS-B, com limites)."""
    from scipy.optimize import minimize

    zm = np.array([_logit(r.market_prob) for r in rows])
    d = np.array([_logit(r.model) for r in rows]) - zm
    w = np.array([r.won for r in rows], dtype=float)
    lo = np.array([r.lost for r in rows], dtype=float)

    def loss(theta: np.ndarray) -> tuple[float, np.ndarray]:
        c, b = (theta[0], theta[1]) if with_shift else (0.0, theta[0])
        p = 1 / (1 + np.exp(-(zm + c + b * d)))
        value = -float(np.sum(w * np.log(p + 1e-12) + lo * np.log(1 - p + 1e-12)))
        resid = w * (1 - p) - lo * p
        grad_b = -float(np.sum(resid * d))
        return value, (np.array([-float(np.sum(resid)), grad_b]) if with_shift else np.array([grad_b]))

    if with_shift:
        bounds = [(-MAX_SHIFT, MAX_SHIFT), SLOPE_RANGE]
        res = minimize(loss, np.array([0.0, 1.0]), jac=True, method="L-BFGS-B", bounds=bounds)
        return float(res.x[0]), float(res.x[1])
    res = minimize(loss, np.array([1.0]), jac=True, method="L-BFGS-B", bounds=[SLOPE_RANGE])
    return 0.0, float(res.x[0])


def _brier_v2(rows: list[PredictionLog], corr: Correction) -> float:
    w = np.array([r.won for r in rows], dtype=float)
    lo = np.array([r.lost for r in rows], dtype=float)
    fixed = np.array([shrink(r.model, r.market_prob, *corr) for r in rows])
    return float(np.mean((fixed - w / (w + lo)) ** 2))


def _v2_row(
    market: str, now: datetime, rows: list[PredictionLog], before: dict[str, float], corr: Correction
) -> CalibrationShift:
    return CalibrationShift(
        market=market,
        fitted_at=now,
        samples=len(rows),
        shift=corr[0],
        slope=corr[1],
        model_mean=before["model_mean"],
        real_mean=before["real_mean"],
        market_mean=before["market_mean"],
        brier_model=before["brier_model"],
        brier_fixed=_brier_v2(rows, corr),
        brier_market=before["brier_market"],
    )


def fit(db: Session, now: datetime) -> str:
    """Tarefa diária: ajusta a correção dos mercados com amostra suficiente (só previsões já liquidadas): a v1
    (deslocamento, do estudo de CLV) e a v2 (deslocamento e peso da discordância), mais o peso de cada família."""
    from intellisports.domain import markets
    from intellisports.services import prelive_journal

    done = []
    pooled: dict[str, list[PredictionLog]] = {}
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
        if two_sided(market):
            corr = fit_v2(rows)
            db.add(_v2_row(market, now, rows, before, corr))
            done.append(f"{market} v2 c={corr[0]:+.2f} b={corr[1]:.2f}")
    for market in prelive_journal.all_market_keys():
        family = markets.family_of(market)
        if two_sided(market) and family:
            pooled.setdefault(family, []).extend(_settled(db, market))
    for family, rows in pooled.items():
        if len(rows) >= MIN_SAMPLES:
            corr = fit_v2(rows, with_shift=False)
            db.add(_v2_row(POOLED + family, now, rows, _stats(rows), corr))
            done.append(f"{family} v2 b={corr[1]:.2f}")
    db.commit()
    return f"{len(done)} ajustes" + (": " + ", ".join(done) if done else " (amostra pequena)")


def report(db: Session) -> list[dict[str, Any]]:
    """Situação de cada mercado: registro, liquidadas, médias (modelo, real, casa), Brier e correção em vigor."""
    from intellisports.services import prelive_journal

    current = {}
    for row in db.scalars(
        select(CalibrationShift).where(CalibrationShift.slope.is_(None)).order_by(CalibrationShift.fitted_at)
    ):
        current[row.market] = row
    v2 = corrections(db)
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
            "v2_shift": round(correction_for(market, v2)[0], 3),
            "v2_slope": round(correction_for(market, v2)[1], 3),
            "v2_own": market in v2,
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
