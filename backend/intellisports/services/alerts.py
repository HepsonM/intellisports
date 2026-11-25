"""Motor de alertas ao vivo (Fase 7): regras do usuário avaliadas a cada foto do jogo.

Exemplo: "minuto 60–80, empate, pressão do mandante acima de 60 por 6 minutos, com pelo menos 1 finalização no gol
e 2 escanteios dele nos últimos 10 minutos → avisar", com período de silêncio entre avisos.

Pela regra 7, **toda regra registrada soma no N de tentativas**: inventar regras olhando jogos é uma forma de
tentar até achar algo. O alerta é um aviso para olhar o jogo; não registra aposta nem passa pelo Agente de Risco.
A taxa de acerto aparece a partir dos jogos acompanhados (gol nos 15 minutos seguintes ao alerta), sempre com o
tamanho da amostra: sem histórico minuto a minuto, não há backtest antigo dessas regras.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from intellisports.models import AlertEvent, AlertRule, LiveEvent, LiveSnapshot, Match, Team
from intellisports.services import notifications, pressure

FOLLOW_UP_MINUTES = 15
WINDOW = 10


class RuleConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    minute_from: int = Field(default=0, ge=0, le=120)
    minute_to: int = Field(default=95, ge=0, le=125)
    score_state: Literal["any", "level", "home_ahead", "away_ahead", "not_level"] = "any"
    max_total_goals: int | None = Field(default=None, ge=0, le=15)
    pressure_side: Literal["none", "home", "away", "either", "losing"] = "either"
    pressure_min: float = Field(default=60.0, ge=0, le=100)
    pressure_minutes: int = Field(default=5, ge=1, le=30)
    min_shots_on_10: int = Field(default=0, ge=0, le=20)  # do time pressionando, nos últimos 10 minutos
    min_corners_10: int = Field(default=0, ge=0, le=20)
    cooldown_minutes: int = Field(default=15, ge=1, le=120)

    @model_validator(mode="after")
    def _check(self) -> "RuleConfig":
        if self.minute_from > self.minute_to:
            raise ValueError("O minuto inicial precisa ser menor que o final.")
        return self


def count_rules(db: Session, user_id: uuid.UUID) -> int:
    return int(db.scalar(select(func.count()).select_from(AlertRule).where(AlertRule.user_id == user_id)) or 0)


def _window_sum(snapshots: list[LiveSnapshot], side: str, key: str, minute: int) -> float:
    """Quanto o time acumulou numa estatística nos últimos 10 minutos (pela diferença entre fotos)."""
    current = snapshots[-1].stats.get(side, {}).get(key, 0.0) if snapshots else 0.0
    before = [s for s in snapshots if s.minute <= minute - WINDOW]
    base = before[-1].stats.get(side, {}).get(key, 0.0) if before else 0.0
    return max(0.0, float(current) - float(base))


@dataclass(frozen=True)
class Check:
    ok: bool
    side: str | None
    reason: str


def check(config: RuleConfig, snapshots: list[LiveSnapshot], points: list[pressure.PressurePoint]) -> Check:
    if not snapshots:
        return Check(False, None, "sem fotos")
    last = snapshots[-1]
    minute, hg, ag = last.minute, last.home_goals, last.away_goals
    if not config.minute_from <= minute <= config.minute_to:
        return Check(False, None, "fora da faixa de minutos")
    states = {
        "any": True,
        "level": hg == ag,
        "home_ahead": hg > ag,
        "away_ahead": ag > hg,
        "not_level": hg != ag,
    }
    if not states[config.score_state]:
        return Check(False, None, "placar diferente do pedido")
    if config.max_total_goals is not None and hg + ag > config.max_total_goals:
        return Check(False, None, "gols demais")
    if config.pressure_side == "none":
        return Check(True, None, "condições de minuto e placar")
    if config.pressure_side == "losing":
        if hg == ag:
            return Check(False, None, "ninguém está perdendo")
        sides = ["home" if hg < ag else "away"]
    elif config.pressure_side == "either":
        sides = ["home", "away"]
    else:
        sides = [config.pressure_side]
    for side in sides:
        if pressure.sustained_minutes(points, side, config.pressure_min) < config.pressure_minutes:
            continue
        if _window_sum(snapshots, side, "shots_on", minute) < config.min_shots_on_10:
            continue
        if _window_sum(snapshots, side, "corners", minute) < config.min_corners_10:
            continue
        return Check(True, side, "pressão sustentada")
    return Check(False, None, "pressão abaixo do pedido")


def evaluate(
    db: Session, user_id: uuid.UUID, match: Match, now: datetime, source: str = "api_football"
) -> list[AlertEvent]:
    rules = list(db.scalars(select(AlertRule).where(AlertRule.user_id == user_id, AlertRule.active.is_(True))))
    if not rules:
        return []
    snapshots = list(
        db.scalars(
            select(LiveSnapshot)
            .where(LiveSnapshot.match_id == match.id, LiveSnapshot.source == source)
            .order_by(LiveSnapshot.captured_at)
        )
    )
    if not snapshots:
        return []
    points = pressure.series(pressure.snapshot_points(snapshots))
    last = snapshots[-1]
    names = {
        "home": (db.get(Team, match.home_team_id) or Team(name="Mandante")).name,
        "away": (db.get(Team, match.away_team_id) or Team(name="Visitante")).name,
    }
    created = []
    for rule in rules:
        config = RuleConfig.model_validate(rule.config)
        result = check(config, snapshots, points)
        if not result.ok:
            continue
        previous = db.scalar(
            select(func.max(AlertEvent.minute)).where(AlertEvent.rule_id == rule.id, AlertEvent.match_id == match.id)
        )
        if previous is not None and last.minute - previous < config.cooldown_minutes:
            continue
        who = f" Pressão de {names[result.side]}." if result.side else ""
        event = AlertEvent(
            rule_id=rule.id,
            match_id=match.id,
            at=now,
            minute=last.minute,
            home_goals=last.home_goals,
            away_goals=last.away_goals,
            message=(
                f"{rule.name}: {names['home']} {last.home_goals} × {last.away_goals} {names['away']}, "
                f"{last.minute}'.{who} "
                + (
                    "Dados ao vivo da Sportmonks, com cerca de 1 minuto de atraso."
                    if source == "sportmonks"
                    else "Os dados ao vivo do plano grátis chegam com alguns minutos de atraso."
                )
            ),
        )
        db.add(event)
        created.append(event)
        notifications.notify(db, user_id, "alert", f"Alerta: {rule.name}", event.message, "/ao-vivo", now)
    if created:
        db.commit()
    return created


@dataclass(frozen=True)
class RuleStats:
    alerts: int
    evaluated: int  # alertas de jogos já encerrados
    goal_after: int  # com gol nos 15 minutos seguintes


def rule_stats(db: Session, rule_id: int) -> RuleStats:
    events = list(db.scalars(select(AlertEvent).where(AlertEvent.rule_id == rule_id)))
    evaluated = goal_after = 0
    for e in events:
        match = db.get(Match, e.match_id)
        if match is None or match.status != "finished":
            continue
        evaluated += 1
        goal = db.scalar(
            select(func.count())
            .select_from(LiveEvent)
            .where(
                LiveEvent.match_id == e.match_id,
                LiveEvent.type == "Goal",
                LiveEvent.detail != "Missed Penalty",
                LiveEvent.minute > e.minute,
                LiveEvent.minute <= e.minute + FOLLOW_UP_MINUTES,
            )
        )
        goal_after += 1 if goal else 0
    return RuleStats(len(events), evaluated, goal_after)
