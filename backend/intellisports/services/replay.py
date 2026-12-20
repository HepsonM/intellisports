"""Replay de regras de alerta sobre os jogos já gravados (fotos de minuto a minuto, eventos e odds ao vivo).

Para cada jogo encerrado do período, percorre as fotos em ordem e, em cada uma, avalia a regra **só com o que se sabia
naquele minuto**: fotos até ali, eventos vistos até a hora da foto e a odd ao vivo mais recente de até 3 minutos antes
(mercado travado não vale). O período de silêncio é respeitado. Cada disparo vira uma entrada simulada, liquidada como
os alertas de verdade.

Pela regra 7, **testar uma variação de regra é uma tentativa**: cada configuração diferente que passa pelo replay fica
registrada e soma no N (`rule_explorations`). Por isso o replay serve para explorar com método (o laboratório com
treino e validação vem em seguida), e não para ajustar parâmetros até o passado dar lucro.
"""

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from intellisports.models import AlertEvent, LiveEvent, LiveOdds, LiveSnapshot, Match, RuleExploration, as_utc
from intellisports.services import alerts, api_football, live_insights, pressure

SOURCE = "api_football"
ADDED_2026_12_06 = (
    "scenarios", "min_shots_on_total", "min_possession_total", "min_appm_total", "min_appm_10", "min_cg_total",
    "no_goal_from", "no_goal_to", "min_shot_rate_total", "focus_score", "recent_shots_on_or", "recent_appm_or",
    "min_corners_5", "max_odd", "min_corner_lead_ht", "min_peak_pressure_ht", "max_line_ahead",
    "min_shots_5",
)  # fmt: skip


@dataclass
class ReplayResult:
    games: int = 0
    alerts: int = 0
    with_odds: int = 0
    settled: int = 0
    wins: float = 0.0
    profit: float = 0.0
    odds: list[float] = field(default_factory=list)
    profits: list[float] = field(default_factory=list)  # lucro de cada entrada decidida, na ordem
    probs: list[float] = field(default_factory=list)
    entries: list[dict[str, Any]] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        return {
            "games": self.games,
            "alerts": self.alerts,
            "with_odds": self.with_odds,
            "settled": self.settled,
            "wins": self.wins,
            "hit_rate": self.wins / self.settled if self.settled else None,
            "profit": round(self.profit, 3),
            "roi": self.profit / self.settled if self.settled else None,
            "avg_odd": sum(self.odds) / len(self.odds) if self.odds else None,
            "market_prob": sum(self.probs) / len(self.probs) if self.probs else None,
        }


def config_hash(config: alerts.RuleConfig) -> str:
    dump = config.model_dump()
    for key in ADDED_2026_12_06:
        # Campos novos de 06/12/2026: no valor padrão, a configuração é a mesma de antes (o hash não muda e o N não
        # infla).
        if not dump.get(key):
            dump.pop(key, None)
    return hashlib.sha256(json.dumps(dump, sort_keys=True).encode()).hexdigest()


def record_exploration(db: Session, user_id: uuid.UUID, config: alerts.RuleConfig, now: datetime) -> bool:
    """Registra a configuração como tentativa (uma vez por configuração). Devolve True se é nova."""
    digest = config_hash(config)
    exists = db.scalar(
        select(RuleExploration).where(RuleExploration.user_id == user_id, RuleExploration.config_hash == digest)
    )
    if exists is not None:
        return False
    db.add(RuleExploration(user_id=user_id, config_hash=digest, config=config.model_dump(), first_at=now))
    db.commit()
    return True


def count_explorations(db: Session, user_id: uuid.UUID) -> int:
    return int(
        db.scalar(select(func.count()).select_from(RuleExploration).where(RuleExploration.user_id == user_id)) or 0
    )


def _market_row(odds: list[LiveOdds], at: datetime) -> LiveOdds | None:
    before = [o for o in odds if as_utc(o.captured_at) <= at]
    if not before:
        return None
    row = before[-1]
    if row.blocked or at - as_utc(row.captured_at) > alerts.MARKET_MAX_AGE:
        return None
    return row


@dataclass
class Step:
    """Uma foto do jogo com tudo o que se sabia até ela (calculado uma vez e reaproveitado por todas as variações)."""

    snap: LiveSnapshot
    at: datetime
    prefix: list[LiveSnapshot]
    points: list[pressure.PressurePoint]
    seen: list[LiveEvent]
    possession: list[tuple[int, float]]
    market: LiveOdds | None


def load_steps(db: Session, match: Match) -> list[Step]:
    snaps = list(
        db.scalars(
            select(LiveSnapshot)
            .where(LiveSnapshot.match_id == match.id, LiveSnapshot.source == SOURCE)
            .order_by(LiveSnapshot.captured_at)
        )
    )
    if len(snaps) < 2:
        return []
    events = list(db.scalars(select(LiveEvent).where(LiveEvent.match_id == match.id, LiveEvent.source == SOURCE)))
    odds = list(db.scalars(select(LiveOdds).where(LiveOdds.match_id == match.id).order_by(LiveOdds.captured_at)))
    # A série completa cortada no minuto da foto é igual à série calculada só com as fotos até ali; o mesmo vale
    # para a posse recente (cada ponto só usa fotos anteriores).
    full = pressure.series(pressure.snapshot_points(snaps))
    possession = live_insights.recent_possession(snaps)
    steps = []
    for i, snap in enumerate(snaps):
        if snap.status in api_football.FINISHED or snap.status in ("NS", "TBD", "HT"):
            continue
        at = as_utc(snap.captured_at)
        steps.append(
            Step(
                snap=snap,
                at=at,
                prefix=snaps[: i + 1],
                points=[p for p in full if p.minute <= snap.minute],
                seen=[e for e in events if as_utc(e.seen_at) <= at],
                possession=[x for x in possession if x[0] <= snap.minute],
                market=_market_row(odds, at),
            )
        )
    return steps


def replay_steps(db: Session, config: alerts.RuleConfig, match: Match, steps: list[Step], result: ReplayResult) -> None:
    if not steps:
        return
    result.games += 1
    last_fired: int | None = None
    needs_favorite = bool(config.scenarios) or config.pressure_side == "favorite"
    favorite = (alerts.favorite_of(db, match) or "unknown") if needs_favorite else None
    for step in steps:
        snap = step.snap
        check = alerts.check(config, step.prefix, step.points, step.seen, step.possession, favorite)
        if not check.ok:
            continue
        if last_fired is not None and snap.minute - last_fired < config.cooldown_minutes:
            continue
        line, odd, fair = alerts.market_at(
            step.market, config.target, check.side, snap, config.race_n, config.max_line_ahead
        )
        if odd is None:
            continue  # sem preço não dispara, como ao vivo (alerts.evaluate)
        if not alerts.price_ok(config, odd):
            continue  # abaixo da odd mínima da regra, como ao vivo
        last_fired = snap.minute
        alert = AlertEvent(
            rule_id=0,
            match_id=match.id,
            at=step.at,
            minute=snap.minute,
            home_goals=snap.home_goals,
            away_goals=snap.away_goals,
            message="",
            side=check.side,
            market=config.target,
            line=line,
            odd=odd,
            fair=fair,
        )
        profit = alerts.settle(db, alert)
        result.alerts += 1
        if odd is not None:
            result.with_odds += 1
            if profit is not None:
                result.settled += 1
                result.profit += profit
                result.profits.append(profit)
                result.wins += alerts._win_share(profit, odd)
                result.odds.append(odd)
                if fair is not None:
                    result.probs.append(fair)
        result.entries.append(
            {
                "match_id": match.id,
                "minute": snap.minute,
                "score": f"{snap.home_goals} × {snap.away_goals}",
                "side": check.side,
                "line": line,
                "odd": odd,
                "fair": fair,
                "profit": profit,
            }
        )


WAIT_FINAL = timedelta(days=7)


def awaiting_final(db: Session, match: Match, now: datetime) -> bool:
    """Coleta parada no meio do jogo, ainda sem a foto final (`live_feed.recover_finals` busca). Os estudos que
    processam cada jogo uma vez só esperam até 7 dias por ela: sem isso, um gol não visto viraria "não houve gol"."""
    if now - as_utc(match.kickoff_utc) >= WAIT_FINAL:
        return False
    last = db.scalar(
        select(LiveSnapshot.status)
        .where(LiveSnapshot.match_id == match.id, LiveSnapshot.source == SOURCE)
        .order_by(LiveSnapshot.captured_at.desc())
        .limit(1)
    )
    return last is not None and last not in api_football.FINISHED


def finished_matches(db: Session, since: datetime, until: datetime, leagues: list[str] | None = None) -> list[Match]:
    with_snapshots = select(LiveSnapshot.match_id).where(LiveSnapshot.source == SOURCE).distinct()
    query = (
        select(Match)
        .where(
            Match.id.in_(with_snapshots),
            Match.status == "finished",
            Match.kickoff_utc >= since,
            Match.kickoff_utc < until,
        )
        .order_by(Match.kickoff_utc, Match.id)
    )
    if leagues:
        query = query.where(Match.league.in_(leagues))
    return list(db.scalars(query))


def replay_many(
    db: Session,
    configs: list[alerts.RuleConfig],
    since: datetime,
    until: datetime,
    leagues: list[str] | None = None,
) -> list[ReplayResult]:
    """Várias variações de uma vez: cada jogo é lido e preparado uma só vez."""
    results = [ReplayResult() for _ in configs]
    for match in finished_matches(db, since, until, leagues):
        steps = load_steps(db, match)
        for config, result in zip(configs, results, strict=True):
            replay_steps(db, config, match, steps, result)
    return results


def replay(
    db: Session,
    config: alerts.RuleConfig,
    since: datetime,
    until: datetime,
    leagues: list[str] | None = None,
) -> ReplayResult:
    """Replay da regra nos jogos encerrados com apito no período (e coletados pela API-Football)."""
    return replay_many(db, [config], since, until, leagues)[0]
