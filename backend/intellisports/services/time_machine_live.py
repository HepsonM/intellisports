"""Máquina do tempo ao vivo: uma regra minuto a minuto (as mesmas condições das regras de alerta) testada no replay.

- **Explorar:** replay em todos os jogos já gravados, só com o que se sabia em cada minuto e com a odd ao vivo do
  momento. Cada configuração nova soma 1 no N (`rule_explorations`, a mesma contagem do replay do Diário).
- **Validar:** congela a regra agora e acompanha só os jogos com apito **depois** do congelamento. Critério fixo no
  código: 100 entradas com odd, lucro médio por entrada > 0 com p < 0,05 (teste t unilateral). Não soma de novo no N
  (é a mesma hipótese, agora em jogos que ela nunca viu).
- **Ranking:** explorações com 20+ entradas decididas, pelo retorno; validações pelo progresso e pelo resultado.

O histórico de 66 mil jogos não entra aqui: ele tem só os lances (gols, cartões), sem as estatísticas de cada minuto
nem odds ao vivo. Por isso a amostra do ao vivo é pequena e cresce a cada dia de coleta.
"""

import math
import uuid
from datetime import UTC, datetime
from typing import Any

from scipy import stats
from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.models import TimeMachineRun, as_utc
from intellisports.services import alerts, replay

COLLECTION_START = datetime(2026, 11, 24, tzinfo=UTC)  # primeiras fotos minuto a minuto da API-Football
MIN_RANKED = 20
VALIDATION_ENTRIES = 100
VALIDATION_P = 0.05

SCORE = {
    "level": "empatado", "home_ahead": "mandante na frente", "away_ahead": "visitante na frente",
    "not_level": "alguém na frente",
}  # fmt: skip
SIDE = {"home": "mandante", "away": "visitante", "either": "qualquer time", "losing": "quem está perdendo"}


class LiveError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def describe(c: alerts.RuleConfig) -> list[str]:
    out = [alerts.TARGETS[c.target], f"minutos {c.minute_from}–{c.minute_to}"]
    if c.score_state != "any":
        out.append(SCORE[c.score_state])
    if c.max_total_goals is not None:
        out.append(f"até {c.max_total_goals} gols no placar")
    if c.pressure_side != "none":
        out.append(f"pressão de {SIDE[c.pressure_side]} ≥ {c.pressure_min:g} por {c.pressure_minutes} min")
    for value, text in (
        (c.min_shots_on_10, "chutes no gol em 10 min ≥ {}"), (c.min_shots_10, "chutes em 10 min ≥ {}"),
        (c.min_corners_10, "escanteios em 10 min ≥ {}"), (c.min_xg_10, "xG em 10 min ≥ {}"),
        (c.min_possession_5, "posse nos últimos 5 min ≥ {}%"),
    ):  # fmt: skip
        if value:
            out.append(text.format(f"{value:g}"))
    if c.red_card == "opponent_down":
        out.append("adversário com um a menos")
    elif c.red_card == "no_red":
        out.append("sem expulsão")
    elif c.red_card == "focus_not_down":
        out.append("time em foco sem um a menos")
    if c.require_strong_pressure:
        out.append("selo Forte Pressão")
    return out


def title(c: alerts.RuleConfig) -> str:
    return f"Ao vivo · {alerts.TARGETS[c.target]} · {c.minute_from}–{c.minute_to}'"[:120]


def _result(db: Session, config: alerts.RuleConfig, since: datetime, until: datetime) -> dict[str, Any]:
    r = replay.replay(db, config, since, until)
    summary = r.summary()
    profits = r.profits
    p_value = None
    if len(profits) >= 2 and len(set(profits)) > 1:
        p_value = float(stats.ttest_1samp(profits, 0.0, alternative="greater").pvalue)
    summary["p_value"] = None if p_value is None or math.isnan(p_value) else p_value
    summary["entries"] = r.entries[-60:]
    return summary


def _rows(db: Session, user_id: uuid.UUID) -> list[TimeMachineRun]:
    return list(
        db.scalars(
            select(TimeMachineRun)
            .where(TimeMachineRun.user_id == user_id, TimeMachineRun.kind == "live")
            .order_by(TimeMachineRun.created_at.desc())
        )
    )


def explore(db: Session, user_id: uuid.UUID, config: alerts.RuleConfig, now: datetime) -> tuple[TimeMachineRun, bool]:
    """Roda o replay em todos os jogos gravados. A mesma configuração reaproveita a linha (e não soma de novo no N)."""
    new_trial = replay.record_exploration(db, user_id, config, now)
    digest = replay.config_hash(config)
    row = next(
        (
            r
            for r in _rows(db, user_id)
            if r.role == "explore" and replay.config_hash(alerts.RuleConfig.model_validate(r.conditions)) == digest
        ),
        None,
    )
    if row is None:
        row = TimeMachineRun(
            user_id=user_id, kind="live", role="explore", title=title(config), conditions=config.model_dump()
        )
        db.add(row)
    row.result = {**_result(db, config, COLLECTION_START, now), "until": now.isoformat()}
    db.commit()
    return row, new_trial


def validate(db: Session, user_id: uuid.UUID, explore_id: uuid.UUID, now: datetime) -> TimeMachineRun:
    parent = db.get(TimeMachineRun, explore_id)
    if parent is None or parent.user_id != user_id or parent.kind != "live" or parent.role != "explore":
        raise LiveError("not_found", "Exploração não encontrada.")
    if db.scalar(select(TimeMachineRun).where(TimeMachineRun.parent_id == parent.id)) is not None:
        raise LiveError("already_validated", "Esta regra já está em validação: a validação é uma só.")
    row = TimeMachineRun(
        user_id=user_id,
        kind="live",
        role="validate",
        parent_id=parent.id,
        title=parent.title,
        conditions=parent.conditions,
        created_at=now,
    )
    db.add(row)
    db.commit()
    return row


def _verdict(result: dict[str, Any]) -> dict[str, Any]:
    n = int(result.get("settled") or 0)
    roi, p = result.get("roi"), result.get("p_value")
    if n < VALIDATION_ENTRIES:
        status = "em andamento"
    elif roi is not None and roi > 0 and p is not None and p < VALIDATION_P:
        status = "aprovado"
    else:
        status = "reprovado"
    checks = [
        {"name": "Entradas decididas", "ok": n >= VALIDATION_ENTRIES, "detail": f"{n} de {VALIDATION_ENTRIES}"},
        {
            "name": "Lucro médio por entrada > 0 (p < 0,05)",
            "ok": bool(roi is not None and roi > 0 and p is not None and p < VALIDATION_P),
            "detail": "–" if roi is None else f"{roi:+.1%} por entrada" + (f", p = {p:.3f}" if p is not None else ""),
        },
    ]
    return {"status": status, "checks": checks}


def summary(db: Session, row: TimeMachineRun, now: datetime) -> dict[str, Any]:
    config = alerts.RuleConfig.model_validate(row.conditions)
    # Validação: só jogos com apito depois do congelamento (a regra nunca viu nenhum deles).
    result = _result(db, config, as_utc(row.created_at), now) if row.role == "validate" else row.result or {}
    item = {
        "id": str(row.id),
        "kind": "live",
        "role": row.role,
        "parent_id": str(row.parent_id) if row.parent_id else None,
        "title": row.title,
        "conditions": row.conditions,
        "description": describe(config),
        "created_at": as_utc(row.created_at).isoformat(),
        "status": "done",
        "games": result.get("games", 0),
        "alerts": result.get("alerts", 0),
        "with_odds": result.get("with_odds", 0),
        "bets": result.get("settled", 0),
        "hit_rate": result.get("hit_rate"),
        "market_prob": result.get("market_prob"),
        "average_odd": result.get("avg_odd"),
        "profit": result.get("profit"),
        "roi": result.get("roi"),
        "p_value": result.get("p_value"),
        "entries": result.get("entries", []),
        "until": result.get("until"),
    }
    item["verdict"] = _verdict(result) if row.role == "validate" else {"status": "exploracao", "checks": []}
    return item


def detail(db: Session, row: TimeMachineRun, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    item = summary(db, row, now)
    child = db.scalar(select(TimeMachineRun).where(TimeMachineRun.parent_id == row.id))
    item["validation"] = summary(db, child, now) if child else None
    item["validated"] = child is not None
    return item


def overview(db: Session, user_id: uuid.UUID, now: datetime) -> dict[str, Any]:
    rows = _rows(db, user_id)
    explorations = [summary(db, r, now) for r in rows if r.role == "explore"]
    validations = [summary(db, r, now) for r in rows if r.role == "validate"]
    validated = {v["parent_id"] for v in validations}
    for item in explorations:
        item["validated"] = item["id"] in validated
        item.pop("entries")
    for item in validations:
        item.pop("entries")
    ranked = sorted((i for i in explorations if i["bets"] >= MIN_RANKED), key=lambda i: i["roi"] or -9.0, reverse=True)
    return {
        "games": len(replay.finished_matches(db, COLLECTION_START, now)),
        "min_ranked": MIN_RANKED,
        "validation_entries": VALIDATION_ENTRIES,
        "explorations": ranked,
        "validations": validations,
        "recent": explorations[:30],
        "targets": alerts.TARGETS,
    }
