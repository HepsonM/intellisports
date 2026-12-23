"""Laboratório adaptativo das regras de alerta (pedido do usuário em 25/11/2026: "dinâmico e adaptável até
encontrar os mais consistentes").

Adapta-se sem se enganar, com o mesmo princípio do Avaliador (walk-forward):

1. **Variações:** para cada regra ativa, uma grade pequena (limite de pressão −10/igual/+10 e o sinal principal −1/
   igual/+1: chutes no gol nas regras de gol, escanteios nas de escanteio). Cada variação nova soma 1 no N.
2. **Treino:** replay de todas as variações nos jogos gravados **antes** do início do ciclo (150+ jogos encerrados com
   odds ao vivo).
3. **Seleção:** só variações com 30+ entradas decididas e lucro médio positivo; as 3 melhores pelo limite inferior
   (média − 1 erro-padrão), para não premiar sorte de amostra pequena.
4. **Validação:** as 3 ficam congeladas e são medidas só em jogos com apito **depois** do início do ciclo, até 100
   entradas decididas cada (ou 8 semanas).
5. **Aprovação:** lucro médio por entrada > 0 à odd real (margem já descontada), teste t unilateral com
   p < 0,05 / 3 (correção pelos candidatos).
6. **Promoção:** a aprovada vira regra ativa "Lab · …"; as reprovadas ficam registradas. Nada é apagado.

O protocolo de cada ciclo fica congelado com hash. Um ciclo por vez; ao terminar, o próximo começa com todos os dados
anteriores no treino.
"""

import hashlib
import json
import math
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.evaluation import stats
from intellisports.models import AlertRule, LabCycle, LiveOdds, Match, as_utc
from intellisports.services import alerts, notifications, replay
from intellisports.services.leagues import STUDY_LEAGUES

PROTOCOL: dict[str, Any] = {
    "version": 1,
    "pressure_deltas": [-10, 0, 10],
    "signal_deltas": [-1, 0, 1],
    "signal_by_target": {
        "next_goal_side": "min_shots_on_10",
        "over_main": "min_shots_on_10",
        "next_corner_side": "min_corners_10",
        "corners_over_main": "min_corners_10",
        "cards_over_main": "min_fouls_10",
        "goals_limit_ft": "min_shots_on_10",
        "goals_limit_ht": "min_shots_on_10",
        "corners_limit_ft": "min_corners_10",
        "corners_limit_ht": "min_corners_10",
        "corners_asian_next": "min_corners_10",
        "corners_asian_ht": "min_corners_10",
        "corners_asian_main": "min_corners_10",
        "corners_asian_main_ht": "min_corners_10",
        "corner_race": "min_corners_10",
    },
    "min_training_games": 150,
    "min_training_entries": 30,
    "candidates": 3,
    "validation_entries": 100,
    "validation_weeks": 8,
    "alpha": 0.05,
    "selection": "lucro médio − 1 erro-padrão, só com lucro médio > 0",
    "approval": "teste t unilateral do lucro por entrada > 0, p < alpha / candidatos",
}
LAB_DATA_START = datetime(2026, 11, 25, tzinfo=UTC)  # início das odds ao vivo gravadas
# Pausa das ideias novas (decisão do usuário em 22/12/2026, com 187 tentativas no N): até o relatório da observação,
# nenhum ciclo novo começa sozinho (cada ciclo gera variações que somam no N). O ciclo em andamento segue a validação
# registrada. Fora do PROTOCOL para não mudar o hash dos ciclos.
NEW_CYCLES_PAUSED_UNTIL = datetime(2027, 2, 23, 3, 0, tzinfo=UTC)  # 23/02/2027, 00:00 de Brasília


def protocol_hash(protocol: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(protocol, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def variations(base: alerts.RuleConfig, protocol: dict[str, Any] = PROTOCOL) -> list[alerts.RuleConfig]:
    """A grade em torno de uma regra (inclui a própria regra). Sem pressão na regra, só o sinal varia."""
    signal = protocol["signal_by_target"][base.target]
    pressure_deltas = [0] if base.pressure_side == "none" else protocol["pressure_deltas"]
    out: list[alerts.RuleConfig] = []
    seen: set[str] = set()
    for dp in pressure_deltas:
        for ds in protocol["signal_deltas"]:
            changes = {
                "pressure_min": min(100.0, max(0.0, base.pressure_min + dp)),
                signal: max(0, int(getattr(base, signal)) + ds),
            }
            config = base.model_copy(update=changes)
            digest = replay.config_hash(config)
            if digest not in seen:
                seen.add(digest)
                out.append(config)
    return out


def games_with_live_odds(db: Session, until: datetime) -> int:
    """Jogos encerrados, coletados e com odds ao vivo gravadas, com apito antes de `until`."""
    with_odds = select(LiveOdds.match_id).distinct()
    return len(
        list(
            db.scalars(
                select(Match.id).where(
                    Match.id.in_(with_odds),
                    Match.league.in_(STUDY_LEAGUES),
                    Match.status == "finished",
                    Match.kickoff_utc >= LAB_DATA_START,
                    Match.kickoff_utc < until,
                )
            )
        )
    )


def _lower_bound(profits: list[float]) -> float:
    n = len(profits)
    mean = sum(profits) / n
    var = sum((p - mean) ** 2 for p in profits) / (n - 1) if n > 1 else 0.0
    return mean - math.sqrt(var / n)


def _p_value(profits: list[float]) -> float | None:
    test = stats.mean_test(np.array(profits, dtype=float))
    return test[1] if test else None


def active_cycle(db: Session, user_id: uuid.UUID) -> LabCycle | None:
    return db.scalar(
        select(LabCycle).where(LabCycle.user_id == user_id, LabCycle.status == "validating").order_by(LabCycle.id)
    )


def start_cycle(db: Session, user_id: uuid.UUID, now: datetime) -> LabCycle | None:
    """Treina e congela os candidatos. Sem jogos suficientes, não começa (devolve None)."""
    if active_cycle(db, user_id) is not None:
        return None
    games = games_with_live_odds(db, now)
    if games < PROTOCOL["min_training_games"]:
        return None
    bases = [
        r
        for r in db.scalars(
            select(AlertRule).where(AlertRule.user_id == user_id, AlertRule.active).order_by(AlertRule.id)
        )
        if not alerts.is_prelive(r.config)
    ]
    configs: list[tuple[AlertRule, alerts.RuleConfig]] = []
    seen: set[str] = set()
    for rule in bases:
        for config in variations(alerts.RuleConfig.model_validate(rule.config)):
            digest = replay.config_hash(config)
            if digest not in seen:
                seen.add(digest)
                configs.append((rule, config))
    registered = {replay.config_hash(alerts.RuleConfig.model_validate(r.config)) for r in bases}
    new_trials = 0
    for _, config in configs:
        if replay.config_hash(config) not in registered and replay.record_exploration(db, user_id, config, now):
            new_trials += 1
    results = replay.replay_many(db, [c for _, c in configs], LAB_DATA_START, now, list(STUDY_LEAGUES))
    ranked: list[dict[str, Any]] = []
    for (rule, config), result in zip(configs, results, strict=True):
        if result.settled < PROTOCOL["min_training_entries"]:
            continue
        mean = result.profit / result.settled
        if mean <= 0:
            continue
        ranked.append(
            {
                "base_rule_id": rule.id,
                "base_rule": rule.name,
                "label": describe(config),
                "config": config.model_dump(),
                "config_hash": replay.config_hash(config),
                "training": {**result.summary(), "lower_bound": _lower_bound(result.profits)},
            }
        )
    ranked.sort(key=lambda c: c["training"]["lower_bound"], reverse=True)
    cycle = LabCycle(
        user_id=user_id,
        created_at=now,
        status="validating" if ranked else "finished",
        train_games=games,
        variations=len(configs),
        new_trials=new_trials,
        protocol=PROTOCOL,
        protocol_hash=protocol_hash(PROTOCOL),
        candidates=ranked[: PROTOCOL["candidates"]],
        result=None if ranked else {"verdict": "no_candidates"},
        finished_at=None if ranked else now,
    )
    db.add(cycle)
    notifications.notify(
        db,
        user_id,
        "system",
        "Laboratório: ciclo iniciado" if ranked else "Laboratório: nenhuma variação passou no treino",
        f"{len(configs)} variações testadas em {games} jogos; {min(len(ranked), PROTOCOL['candidates'])} candidata(s) "
        "em validação nos jogos novos."
        if ranked
        else f"{len(configs)} variações testadas em {games} jogos; nenhuma teve lucro médio positivo com 30+ entradas.",
        "/diario",
        now,
    )
    db.commit()
    return cycle


def validate_cycle(db: Session, cycle: LabCycle, now: datetime) -> dict[str, Any]:
    """Mede os candidatos congelados só nos jogos depois do início do ciclo; decide quando acaba a validação."""
    start = as_utc(cycle.created_at)
    configs = [alerts.RuleConfig.model_validate(c["config"]) for c in cycle.candidates]
    results = replay.replay_many(db, configs, start, now, list(STUDY_LEAGUES))
    alpha = float(cycle.protocol["alpha"]) / max(1, len(configs))
    deadline = start + timedelta(weeks=int(cycle.protocol["validation_weeks"]))
    target = int(cycle.protocol["validation_entries"])
    rows = []
    for candidate, result in zip(cycle.candidates, results, strict=True):
        p = _p_value(result.profits) if result.settled >= 2 else None
        done = result.settled >= target or now >= deadline
        approved = done and result.settled >= target and p is not None and p < alpha and result.profit > 0
        rows.append(
            {
                "config_hash": candidate["config_hash"],
                "validation": {**result.summary(), "p_value": p},
                "done": done,
                "verdict": ("approved" if approved else "rejected") if done else None,
            }
        )
    return {"alpha": alpha, "deadline": deadline.isoformat(), "candidates": rows}


def describe(config: alerts.RuleConfig) -> str:
    """O que a variação fixa, em poucas palavras: pressão e o sinal principal."""
    signal = PROTOCOL["signal_by_target"][config.target]
    label = {"min_shots_on_10": "chutes no gol", "min_corners_10": "escanteios", "min_fouls_10": "faltas"}[signal]
    pressure = "" if config.pressure_side == "none" else f"pressão {config.pressure_min:g}, "
    return f"{pressure}{label} {getattr(config, signal)}+"


def _promote(db: Session, cycle: LabCycle, candidate: dict[str, Any], now: datetime) -> AlertRule:
    config = alerts.RuleConfig.model_validate(candidate["config"])
    rule = AlertRule(
        user_id=cycle.user_id,
        created_at=now,
        name=f"Lab · {candidate['base_rule'].removeprefix('Modelo · ')} · {describe(config)} (ciclo {cycle.id})"[:120],
        hypothesis=(
            "Aprovada pelo laboratório: lucrou no treino e confirmou nos jogos novos (validação), com correção pelos "
            f"candidatos. Ciclo {cycle.id}, protocolo {cycle.protocol_hash[:8]}. Continua sendo medida."
        ),
        config=config.model_dump(),
        active=True,
    )
    db.add(rule)
    return rule


def run(db: Session, now: datetime) -> str:
    """Uma volta diária: valida o ciclo em andamento (e o encerra se acabou) ou começa um novo."""
    from intellisports.models import User

    lines = []
    for user in db.scalars(select(User)):
        cycle = active_cycle(db, user.id)
        if cycle is None:
            if now < NEW_CYCLES_PAUSED_UNTIL:
                lines.append("pausa de ideias novas até 23/02/2027: nenhum ciclo novo")
                continue
            created = start_cycle(db, user.id, now)
            if created is None:
                games = games_with_live_odds(db, now)
                lines.append(f"aguardando dados: {games} de {PROTOCOL['min_training_games']} jogos")
            else:
                lines.append(f"ciclo {created.id} iniciado: {created.variations} variações, {created.new_trials} novas")
            continue
        status = validate_cycle(db, cycle, now)
        cycle.result = status
        if all(c["done"] for c in status["candidates"]):
            promoted = []
            for candidate, row in zip(cycle.candidates, status["candidates"], strict=True):
                if row["verdict"] == "approved":
                    promoted.append(_promote(db, cycle, candidate, now).name)
            cycle.status, cycle.finished_at = "finished", now
            notifications.notify(
                db,
                user.id,
                "system",
                f"Laboratório: ciclo {cycle.id} encerrado",
                f"Aprovadas e promovidas: {', '.join(promoted)}."
                if promoted
                else "Nenhuma candidata confirmou nos jogos novos. Nada foi promovido.",
                "/diario",
                now,
            )
            lines.append(f"ciclo {cycle.id} encerrado: {len(promoted)} promovida(s)")
        else:
            lines.append(f"ciclo {cycle.id} em validação")
        db.commit()
    return "; ".join(lines) or "sem usuários"


def view(db: Session, user_id: uuid.UUID, now: datetime) -> dict[str, Any]:
    cycles = list(db.scalars(select(LabCycle).where(LabCycle.user_id == user_id).order_by(LabCycle.id.desc())))
    return {
        "protocol": PROTOCOL,
        "games_ready": games_with_live_odds(db, now),
        "data_start": LAB_DATA_START.isoformat(),
        "cycles": [
            {
                "id": c.id,
                "created_at": as_utc(c.created_at).isoformat(),
                "status": c.status,
                "train_games": c.train_games,
                "variations": c.variations,
                "new_trials": c.new_trials,
                "protocol_hash": c.protocol_hash,
                "candidates": c.candidates,
                "result": c.result,
                "finished_at": as_utc(c.finished_at).isoformat() if c.finished_at else None,
            }
            for c in cycles
        ],
    }
