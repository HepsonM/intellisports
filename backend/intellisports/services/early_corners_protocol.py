"""Pré-registro: a casa erra o preço do escanteio nos 10 primeiros minutos? (protocolo v1)

Regra 7: hipótese, amostra, regra de aposta, critério e regra de parada congelados antes de ver qualquer dado, com
hash. Soma 1 no N. O resultado fica escondido até a amostra fechar.

Duas fases, em ordem de horário do apito, só com jogos com apito depois do registro:
1. **Calibração (100 jogos):** nenhuma aposta. Mede o ritmo real de escanteios no começo do jogo: o fator m tal que a
   média de 1 − e^(−m·λ·10/90) seja igual à frequência observada (λ = escanteios esperados no jogo pela linha da
   Pinnacle). Sem isso, a estimativa de ritmo uniforme puxaria sempre para o "mais" por um viés conhecido.
2. **Teste (300 jogos seguintes):** com m congelado, aposta 1 unidade no lado em que a estimativa passa da chance da
   casa sem margem por 5 pontos ou mais (mais, se a estimativa é maior; menos, se é menor), à odd média gravada ~1 h
   antes do apito. Indefinido (escanteio na virada do minuto 10 ou fotos faltando) não entra na amostra.

Aprovação: lucro médio por aposta > 0 no teste t unilateral, p < 0,05, com 100 apostas ou mais na fase de teste.
Não há CLV: só gravamos uma odd desse mercado por jogo, sem fechamento.
"""

import math
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.evaluation import stats
from intellisports.models import LiveSnapshot, Match, PrematchOdds, ProtocolRegistration, User, as_utc
from intellisports.services import early_corners, live, notifications
from intellisports.services.leagues import STUDY_LEAGUES
from intellisports.services.observation import ObservationError, protocol_hash

PROTOCOL_KEY = "early_corners_10m_v1"  # gitleaks:allow (identificador do protocolo, não é segredo)
CALIBRATION_GAMES = 100
TEST_GAMES = 300
MIN_BETS = 100
EDGE = 0.05
ALPHA = 0.05
DEADLINE = datetime(2027, 5, 31, tzinfo=UTC)

PROTOCOL: dict[str, Any] = {
    "key": PROTOCOL_KEY,
    "version": 1,
    "counts_in_n": True,
    "name": "A casa erra o preço do escanteio nos 10 primeiros minutos? (v1)",
    "hypothesis": (
        "A chance de sair escanteio até os 10 minutos estimada pela linha de escanteios do jogo da Pinnacle "
        "(calibrada no começo da amostra) acerta mais que o preço da casa nesse mercado: apostar no lado em que as "
        "duas discordam por 5 pontos ou mais dá lucro depois da margem."
    ),
    "market": "Corners. total between 0 and 10m (mais/menos 0,5), odd média das casas gravada ~1 h antes do apito",
    "competitions": sorted(STUDY_LEAGUES),
    "sample": (
        "Jogos encerrados das 11 competições, com apito depois do registro, com a odd do mercado, a linha de "
        "escanteios do jogo da Pinnacle e o resultado definido pelas fotos minuto a minuto; em ordem de horário."
    ),
    "calibration_games": CALIBRATION_GAMES,
    "test_games": TEST_GAMES,
    "estimate": "1 − e^(−m·λ·10/90); λ pela linha mais equilibrada da Pinnacle sem margem (Poisson)",
    "edge": EDGE,
    "stake": "1 unidade por aposta",
    "criterion": (
        f"Lucro médio por aposta > 0, teste t unilateral com p < {ALPHA:.2f}, com {MIN_BETS}+ apostas na fase de teste."
    ),
    "stop_rule": (
        f"Resultado só ao completar {CALIBRATION_GAMES} + {TEST_GAMES} jogos (tamanho fixo). Sem isso até "
        f"{DEADLINE.date().isoformat()}, inconclusivo."
    ),
    "no_clv": "Sem CLV: só uma odd por jogo nesse mercado, sem fechamento.",
    "deadline": DEADLINE.date().isoformat(),
}


@dataclass(frozen=True)
class Game:
    match_id: int
    kickoff_utc: datetime
    lam: float
    fair_over: float
    odd_over: float
    odd_under: float
    happened: bool


def registration(db: Session, user_id: uuid.UUID) -> ProtocolRegistration | None:
    return db.scalar(
        select(ProtocolRegistration).where(
            ProtocolRegistration.user_id == user_id, ProtocolRegistration.key == PROTOCOL_KEY
        )
    )


def register(db: Session, user: User, now: datetime) -> ProtocolRegistration:
    """Congela o protocolo com data e hash. Uma vez só."""
    if registration(db, user.id) is not None:
        raise ObservationError("already_registered", "O protocolo do escanteio nos 10 minutos já foi registrado.")
    reg = ProtocolRegistration(
        user_id=user.id, key=PROTOCOL_KEY, registered_at=now, protocol=PROTOCOL, protocol_hash=protocol_hash(PROTOCOL)
    )
    db.add(reg)
    notifications.notify(
        db,
        user.id,
        "system",
        "Pré-registro: escanteio nos 10 minutos",
        f"Calibração em {CALIBRATION_GAMES} jogos e teste em {TEST_GAMES}. Soma 1 no N.",
        "/observacao?aba=escanteios",
        now,
    )
    db.commit()
    return reg


def sample(db: Session, since: datetime) -> tuple[list[Game], int]:
    """(jogos válidos em ordem de horário, jogos encerrados com a odd mas indefinidos ou sem a linha da Pinnacle)."""
    rows = db.execute(
        select(Match, PrematchOdds)
        .join(PrematchOdds, PrematchOdds.match_id == Match.id)
        .where(
            PrematchOdds.source == early_corners.SOURCE,
            Match.kickoff_utc >= since,
            Match.status == "finished",
            Match.league.in_(PROTOCOL["competitions"]),
        )
        .order_by(Match.kickoff_utc, Match.id)
    ).all()
    games, skipped = [], 0
    for match, odds in rows:
        prices = odds.prices or {}
        c10 = (prices.get("market_avg") or {}).get("c10") or {}
        if not c10.get("over") or not c10.get("under"):
            continue
        lam = early_corners.lambda_from_lines((prices.get("pinnacle") or {}).get("corners_lines") or {})
        snaps = list(
            db.scalars(
                select(LiveSnapshot).where(
                    LiveSnapshot.match_id == match.id, LiveSnapshot.source == live.API_FOOTBALL_SOURCE
                )
            )
        )
        happened = early_corners.outcome(snaps) if snaps else None
        if lam is None or happened is None:
            skipped += 1
            continue
        over, under = float(c10["over"]), float(c10["under"])
        games.append(
            Game(match.id, as_utc(match.kickoff_utc), lam, (1 / over) / (1 / over + 1 / under), over, under, happened)
        )
    return games, skipped


def calibrate(games: list[Game]) -> float:
    """Fator m que iguala a média das chances estimadas à frequência observada (bissecção)."""
    target = sum(g.happened for g in games) / len(games)
    lo, hi = 0.05, 5.0
    for _ in range(60):
        mid = (lo + hi) / 2
        mean = sum(1 - math.exp(-mid * g.lam * early_corners.WINDOW / 90) for g in games) / len(games)
        if mean < target:
            lo = mid
        else:
            hi = mid
    return round((lo + hi) / 2, 4)


def bets(games: list[Game], m: float) -> list[dict[str, Any]]:
    out = []
    for g in games:
        p = 1 - math.exp(-m * g.lam * early_corners.WINDOW / 90)
        if p - g.fair_over >= EDGE:
            side, odd, won = "over", g.odd_over, g.happened
        elif g.fair_over - p >= EDGE:
            side, odd, won = "under", g.odd_under, not g.happened
        else:
            continue
        out.append({"match_id": g.match_id, "side": side, "odd": odd, "estimate": round(p, 3),
                    "fair": round(g.fair_over, 3), "won": won, "profit": (odd - 1) if won else -1.0})  # fmt: skip
    return out


def evaluate(test_bets: list[dict[str, Any]], complete: bool) -> dict[str, Any]:
    profits = np.array([b["profit"] for b in test_bets], dtype=float)
    n = len(test_bets)
    tested = stats.mean_test(profits) if n >= 3 else None
    ci = stats.bootstrap_ratio_ci(profits, np.ones(n)) if n >= 10 else None
    if not complete:
        verdict = "inconclusive"
    elif n >= MIN_BETS and tested is not None and tested[1] < ALPHA:
        verdict = "approved"
    else:
        verdict = "rejected"
    return {
        "bets": n,
        "over_bets": sum(1 for b in test_bets if b["side"] == "over"),
        "won": sum(1 for b in test_bets if b["won"]),
        "roi": round(float(profits.mean()), 4) if n else None,
        "roi_ci": [round(ci[0], 4), round(ci[1], 4)] if ci else None,
        "p_value": round(tested[1], 4) if tested else None,
        "verdict": verdict,
    }


def section(db: Session, user_id: uuid.UUID, now: datetime) -> dict[str, Any]:
    reg = registration(db, user_id)
    if reg is None:
        return {"registered": False, "protocol": PROTOCOL}
    base: dict[str, Any] = {
        "registered": True,
        "registered_at": as_utc(reg.registered_at).isoformat(),
        "protocol_hash": reg.protocol_hash,
        "protocol": reg.protocol,
        "calibration_target": CALIBRATION_GAMES,
        "test_target": TEST_GAMES,
    }
    if reg.finished_at is not None and reg.result is not None:
        return {**base, **reg.result}
    games, skipped = sample(db, as_utc(reg.registered_at))
    calib, test = games[:CALIBRATION_GAMES], games[CALIBRATION_GAMES : CALIBRATION_GAMES + TEST_GAMES]
    stored: dict[str, Any] = dict(reg.result or {})
    if "calibration" not in stored and len(calib) == CALIBRATION_GAMES:
        # Fator congelado no momento em que a calibração fecha: os jogos do teste nunca mexem nele.
        stored["calibration"] = {
            "m": calibrate(calib),
            "rate": round(sum(g.happened for g in calib) / len(calib), 3),
            "frozen_at": now.isoformat(),
        }
        reg.result = stored
        db.commit()
    view: dict[str, Any] = {
        "calibration_games": len(calib),
        "test_games": len(test),
        "skipped": skipped,
        "calibration": stored.get("calibration"),
        "ready": False,
        "result": None,
    }
    complete = len(test) == TEST_GAMES
    if not complete and now < DEADLINE:
        return {**base, **view}  # sem espiar o teste
    m = stored.get("calibration", {}).get("m")
    result = evaluate(bets(test, m), complete) if m is not None else evaluate([], False)
    view.update(ready=True, result=result, frozen_at=now.isoformat())
    reg.result, reg.finished_at = {**stored, **view}, now
    db.commit()
    return {**base, **view}
