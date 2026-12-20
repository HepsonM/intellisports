"""Diário de entradas: cada disparo de regra de alerta como uma entrada simulada de 1 unidade, à odd ao vivo do minuto.

Não é aposta no papel (não passa pelo Agente de Risco nem mexe na banca): é o registro de "o que teria acontecido",
para medir cada regra contra o mercado. Entrada sem odd no disparo (mercado travado ou sem foto recente) aparece,
mas fica fora do lucro.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from intellisports.models import AlertEvent, AlertRule, Match, Team, as_utc
from intellisports.services import alerts


@dataclass(frozen=True)
class Entry:
    id: int
    at: datetime
    rule_id: int
    rule: str
    match_id: int
    league: str
    home: str
    away: str
    minute: int
    score: str
    side: str | None
    market: str | None
    line: float | None
    odd: float | None
    fair: float | None
    status: str  # pendente | ganhou | meio ganho | devolvida | meia perda | perdeu | sem odd
    profit: float | None
    decided_minute: int | None = None  # minuto do jogo em que a entrada ficou decidida
    decided_at: datetime | None = None
    decided_text: str | None = None  # como foi decidida, com os nomes dos times
    # Força do time em foco no disparo (rank dos alertas ao vivo; descritivo, não provou que acerta mais).
    focus_side: str | None = None
    focus_pressure: float | None = None
    focus_appm_10: float | None = None
    focus_shots_on_10: int | None = None
    focus_xg_10: float | None = None


def status_of(result: float | None, odd: float | None) -> str:
    if odd is None:
        return "sem odd"
    if result is None:
        return "pendente"
    if result > 1e-9:
        return "ganhou" if result >= (odd - 1.0) - 1e-9 else "meio ganho"
    if result < -1e-9:
        return "perdeu" if result <= -1.0 + 1e-9 else "meia perda"
    return "devolvida"


def entries(
    db: Session, user_id: uuid.UUID, rule_id: int | None = None, limit: int = 500, since: datetime | None = None
) -> list[Entry]:
    home, away = aliased(Team), aliased(Team)
    query = (
        select(AlertEvent, AlertRule.name, Match, home.name, away.name)
        .join(AlertRule, AlertRule.id == AlertEvent.rule_id)
        .join(Match, Match.id == AlertEvent.match_id)
        .join(home, home.id == Match.home_team_id)
        .join(away, away.id == Match.away_team_id)
        .where(AlertRule.user_id == user_id)
        .order_by(AlertEvent.at.desc())
        .limit(limit)
    )
    if rule_id is not None:
        query = query.where(AlertEvent.rule_id == rule_id)
    if since is not None:
        query = query.where(AlertEvent.at >= since)
    out = []
    for event, rule_name, match, home_name, away_name in db.execute(query):
        result, how = alerts.outcome(db, event)
        power = alerts.strength(db, event) if result is None and event.odd is not None else None
        out.append(
            Entry(
                id=event.id,
                at=as_utc(event.at),
                rule_id=event.rule_id,
                rule=rule_name,
                match_id=match.id,
                league=match.league,
                home=home_name,
                away=away_name,
                minute=event.minute,
                score=f"{event.home_goals} × {event.away_goals}",
                side=event.side,
                market=event.market,
                line=event.line,
                odd=event.odd,
                fair=event.fair,
                status=status_of(result, event.odd),
                profit=result,
                decided_minute=how.minute if how else None,
                decided_at=how.at if how else None,
                decided_text=how.text.format(home=home_name, away=away_name) if how else None,
                focus_side=power.side if power else None,
                focus_pressure=power.pressure if power else None,
                focus_appm_10=power.appm_10 if power else None,
                focus_shots_on_10=power.shots_on_10 if power else None,
                focus_xg_10=power.xg_10 if power else None,
            )
        )
    return out


def cumulative(rows: list[Entry]) -> dict[int, list[dict[str, Any]]]:
    """Lucro acumulado por regra, na ordem dos disparos, só com entradas decididas."""
    series: dict[int, list[dict[str, Any]]] = {}
    totals: dict[int, float] = {}
    for e in sorted(rows, key=lambda r: r.at):
        if e.profit is None:
            continue
        totals[e.rule_id] = totals.get(e.rule_id, 0.0) + e.profit
        series.setdefault(e.rule_id, []).append({"at": e.at.isoformat(), "profit": round(totals[e.rule_id], 3)})
    return series
