"""Pré-registro: a pressão diz algo que a odd ao vivo do próximo gol ainda não sabe? (protocolo v1)

A pressão v2 compara o índice com o nosso modelo ao vivo (força pelas odds pré-jogo e expulsões). Esta pergunta
compara com o preço do mercado no minuto: se o time que pressiona marca o próximo gol mais vezes do que a odd ao vivo
paga, apostar nele dá lucro depois da margem.

Regra congelada (motor de alertas, rodada pelo replay em cada jogo encerrado depois do registro, só com o que se sabia
em cada minuto): pressão de 50+ por 5 minutos seguidos de qualquer um dos times, entre os minutos 15 e 85, qualquer
placar; uma entrada por jogo (o primeiro minuto em que a condição vale e há preço); mercado "próximo gol" do time que
pressiona, à odd ao vivo do minuto (travada ou velha não vale: sem preço, a regra não dispara e espera o minuto
seguinte).

Amostra fixa: as primeiras 300 entradas com odd e resultado, em ordem de horário do apito, nas 11 competições.
Aprovação: lucro médio por entrada > 0, teste t unilateral, p < 0,05. Resultado escondido até 300 e congelado depois.
Não é independente da pressão v2 (mesmo índice e mesmos jogos).
"""

import uuid
from datetime import UTC, datetime
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.evaluation import stats
from intellisports.models import ProtocolRegistration, User, as_utc
from intellisports.services import alerts, notifications, pressure, replay
from intellisports.services.leagues import STUDY_LEAGUES
from intellisports.services.observation import ObservationError, protocol_hash

PROTOCOL_KEY = "pressure_vs_live_odds_v1"  # gitleaks:allow (identificador do protocolo, não é segredo)
TARGET_ENTRIES = 300
ALPHA = 0.05
DEADLINE = datetime(2027, 5, 31, tzinfo=UTC)
RULE: dict[str, Any] = {
    "minute_from": 15,
    "minute_to": 85,
    "score_state": "any",
    "pressure_side": "either",
    "pressure_min": 50,
    "pressure_minutes": 5,
    "target": "next_goal_side",
    "cooldown_minutes": 120,  # uma entrada por jogo
}

PROTOCOL: dict[str, Any] = {
    "key": PROTOCOL_KEY,
    "version": 1,
    "counts_in_n": True,
    "name": "A pressão diz algo que a odd ao vivo do próximo gol ainda não sabe? (v1)",
    "hypothesis": (
        "Quando um time sustenta pressão de 50+ por 5 minutos, ele marca o próximo gol mais vezes do que a odd ao "
        "vivo desse mercado paga: apostar nele no primeiro momento em que isso acontece dá lucro depois da margem."
    ),
    "rule": RULE,
    "market": (
        "Próximo gol do time que pressiona, à odd ao vivo do minuto (API-Football; provavelmente a bet365). Sem preço "
        "(travada ou foto velha), a regra não dispara e espera o minuto seguinte."
    ),
    "competitions": sorted(STUDY_LEAGUES),
    "sample": (
        f"As primeiras {TARGET_ENTRIES} entradas com odd e resultado, em ordem de horário do apito, nos jogos "
        "encerrados das 11 competições com apito depois do registro; uma entrada por jogo, no máximo."
    ),
    "criterion": f"Lucro médio por entrada > 0, teste t unilateral com p < {ALPHA:.2f}.",
    "stop_rule": (
        f"Resultado só com {TARGET_ENTRIES} entradas (tamanho fixo). Sem isso até {DEADLINE.date().isoformat()}, "
        "inconclusivo."
    ),
    "weights": pressure.PRESSURE_WEIGHTS,
    "window_minutes": pressure.WINDOW_MINUTES,
    "half_life_minutes": pressure.HALF_LIFE_MINUTES,
    "note": "Mesmo índice e mesmos jogos da pressão v2: as duas não são provas independentes.",
    "deadline": DEADLINE.date().isoformat(),
}


def registration(db: Session, user_id: uuid.UUID) -> ProtocolRegistration | None:
    return db.scalar(
        select(ProtocolRegistration).where(
            ProtocolRegistration.user_id == user_id, ProtocolRegistration.key == PROTOCOL_KEY
        )
    )


def register(db: Session, user: User, now: datetime) -> ProtocolRegistration:
    if registration(db, user.id) is not None:
        raise ObservationError("already_registered", "O protocolo da pressão contra a odd ao vivo já foi registrado.")
    reg = ProtocolRegistration(
        user_id=user.id,
        key=PROTOCOL_KEY,
        registered_at=now,
        protocol=PROTOCOL,
        protocol_hash=protocol_hash(PROTOCOL),
        result={"processed": [], "entries": []},
    )
    db.add(reg)
    notifications.notify(
        db,
        user.id,
        "system",
        "Pré-registro: pressão contra a odd ao vivo",
        f"Resultado só com {TARGET_ENTRIES} entradas. Soma 1 no N.",
        "/observacao?aba=pressao",
        now,
    )
    db.commit()
    return reg


def collect(db: Session, reg: ProtocolRegistration) -> dict[str, Any]:
    """Roda a regra congelada nos jogos encerrados ainda não processados; cada jogo é processado uma vez só."""
    state: dict[str, Any] = dict(reg.result or {})
    processed = set(state.get("processed") or [])
    entries = list(state.get("entries") or [])
    config = alerts.RuleConfig.model_validate(reg.protocol["rule"])
    matches = replay.finished_matches(db, as_utc(reg.registered_at), datetime.max.replace(tzinfo=UTC))
    new = [m for m in matches if m.id not in processed and m.league in reg.protocol["competitions"]]
    now = datetime.now(UTC)
    for match in new:
        if replay.awaiting_final(db, match, now):
            continue  # gols depois da última foto ainda desconhecidos
        result = replay.ReplayResult()
        replay.replay_steps(db, config, match, replay.load_steps(db, match), result)
        for e in result.entries:
            if e["odd"] is not None and e["profit"] is not None:
                entries.append({**e, "kickoff": as_utc(match.kickoff_utc).isoformat()})
        processed.add(match.id)
    if new:
        entries.sort(key=lambda e: (e["kickoff"], e["match_id"]))
        state.update(processed=sorted(processed), entries=entries)
        reg.result = state
        db.commit()
    return state


def evaluate(entries: list[dict[str, Any]], complete: bool) -> dict[str, Any]:
    profits = np.array([e["profit"] for e in entries], dtype=float)
    n = len(entries)
    tested = stats.mean_test(profits) if n >= 3 else None
    ci = stats.bootstrap_ratio_ci(profits, np.ones(n)) if n >= 10 else None
    fair = [e["fair"] for e in entries if e.get("fair") is not None]
    if not complete:
        verdict = "inconclusive"
    elif tested is not None and tested[1] < ALPHA:
        verdict = "approved"
    else:
        verdict = "rejected"
    return {
        "entries": n,
        "won": int(sum(1 for e in entries if e["profit"] > 0)),
        "hit_rate": round(sum(1 for e in entries if e["profit"] > 0) / n, 3) if n else None,
        "market_prob": round(sum(fair) / len(fair), 3) if fair else None,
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
        "target": TARGET_ENTRIES,
    }
    if reg.finished_at is not None:
        return {**base, **(reg.result or {}).get("final", {})}
    state = collect(db, reg)
    entries = state.get("entries") or []
    view: dict[str, Any] = {
        "games": len(state.get("processed") or []),
        "collected": min(len(entries), TARGET_ENTRIES),
        "ready": False,
        "result": None,
    }
    complete = len(entries) >= TARGET_ENTRIES
    if not complete and now < DEADLINE:
        return {**base, **view}  # sem espiar
    view.update(ready=True, result=evaluate(entries[:TARGET_ENTRIES], complete), frozen_at=now.isoformat())
    reg.result, reg.finished_at = {**state, "final": view}, now
    db.commit()
    return {**base, **view}
