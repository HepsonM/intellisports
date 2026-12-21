"""Observação no papel (Fase 9): protocolo congelado, coleta da amostra e relatório honesto.

Nenhum componente passou no Avaliador (Fases 4 e 8), então a observação não mede sinais: mede o que existe de fato.

1. **Palpites e apostas no papel** (descritivo, fora do N): CLV por referência, ROI com intervalo, taxa de acerto.
   Serve para o usuário ver se o próprio olho bate o fechamento.
2. **A pressão prevê o próximo gol?** (pré-registrado, **soma 1 no N**). Para cada gol de um jogo acompanhado depois
   do início da observação, mede a pressão de cada time com fotos de até 2 minutos antes do gol (a lição de
   Santos × Grêmio: o próprio lance não pode entrar). Quando um time tem 10 pontos ou mais de pressão a mais, a
   pergunta é se ele marca o próximo gol mais vezes do que a força dos times (odds pré-jogo sem margem e expulsões, o
   modelo ao vivo) já previa. Teste z unilateral: (gols do time pressionando − soma das probabilidades) /
   √Σp(1 − p).
3. **Regras de alerta** (já somam no N quando criadas): frequência de gol nos 15 minutos seguintes ao disparo contra o
   que o modelo ao vivo previa para aquele minuto e placar.

Sem espiar: o resultado do teste da pressão só aparece quando a regra de parada do protocolo é atingida (data mínima
e 60 gols, ou o prazo final). Antes disso, a tela mostra só o tamanho da amostra.
"""

import hashlib
import json
import math
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from intellisports.config import Settings
from intellisports.evaluation import stats
from intellisports.models import (
    AlertEvent,
    AlertRule,
    LiveEvent,
    LiveSnapshot,
    LiveTrack,
    Match,
    Observation,
    PaperBet,
    ProtocolRegistration,
    Signal,
    User,
    as_utc,
)
from intellisports.services import (
    alerts,
    api_football,
    collection,
    live,
    live_model,
    notifications,
    paper_betting,
    risk,
)
from intellisports.services import pressure as pressure_index
from intellisports.services.connections import API_FOOTBALL
from intellisports.services.credentials import MissingCredentialError, load_secret
from intellisports.services.leagues import STUDY_LEAGUES

MIN_DAYS = 91  # 3 meses, como o plano pede
PRESSURE_DEADLINE = datetime(2027, 5, 31, tzinfo=UTC)  # fim das temporadas europeias
PRESSURE_MIN_GOALS = 60
PRESSURE_MIN_GAP = 10.0
PRESSURE_LOOKBACK = 2  # minutos antes do gol: fotos depois disso podem já conter o lance
PRESSURE_MAX_STALENESS = 6  # a última foto usada precisa estar a até 6 minutos do gol
PRESSURE_ALPHA = 0.05
EXCLUDED_GOALS = ("Missed Penalty", "Own Goal")

AUTO_TRACK_MIN_QUOTA = 70  # um jogo gasta ~60 requisições; a reserva da fonte é de 10
AUTO_TRACK_FROM = timedelta(minutes=2)  # depois do apito: antes disso o jogo ainda não está na lista ao vivo
AUTO_TRACK_UNTIL = timedelta(minutes=20)
AUTO_TRACK_LEAGUE_ORDER = ("EPL", "LA_LIGA", "SERIE_A", "BUNDESLIGA", "BRASILEIRAO")

PROTOCOL: dict[str, Any] = {
    "version": 1,
    "min_days": MIN_DAYS,
    "questions": [
        {
            "id": "bets",
            "name": "Palpites e apostas no papel",
            "counts_in_n": False,
            "hypothesis": "Descritivo: CLV, ROI e acerto das apostas registradas no período.",
            "criterion": "CLV médio > 0 com p < 0,05 contra a Pinnacle (ou a média, sem ela), com 100+ apostas.",
        },
        {
            "id": "pressure_next_goal",
            "name": "A pressão prevê o próximo gol?",
            "counts_in_n": True,
            "hypothesis": (
                "Quando um time tem 10+ pontos de pressão a mais que o outro (fotos até 2 min antes do gol), ele "
                "marca o próximo gol mais vezes do que o modelo ao vivo (força pelas odds pré-jogo e expulsões) previa."
            ),
            "sample": (
                "Gols de jogos acompanhados a partir do início da observação; sem gols contra e pênaltis perdidos."
            ),
            "criterion": f"{PRESSURE_MIN_GOALS}+ gols qualificados e teste z unilateral com p < 0,05.",
            "stop_rule": (
                "Resultado só na data mínima com 60+ gols; sem 60 gols, segue até 31/05/2027; abaixo disso, "
                "inconclusivo."
            ),
            "weights": pressure_index.PRESSURE_WEIGHTS,
            "window_minutes": pressure_index.WINDOW_MINUTES,
            "half_life_minutes": pressure_index.HALF_LIFE_MINUTES,
            "min_gap": PRESSURE_MIN_GAP,
            "lookback_minutes": PRESSURE_LOOKBACK,
        },
        {
            "id": "alerts",
            "name": "Regras de alerta",
            "counts_in_n": False,
            "hypothesis": "Descritivo: gol nos 15 min seguintes ao alerta contra o previsto pelo modelo ao vivo.",
            "criterion": "Cada regra já soma 1 no N quando é criada.",
        },
    ],
    "auto_track_rule": (
        "Um jogo por vez, quando a cota do dia tem 70+ requisições: o primeiro jogo das 5 ligas com apito entre 2 e "
        "20 minutos atrás, por horário do apito e, no empate, na ordem Premier League, La Liga, Serie A, Bundesliga, "
        "Brasileirão. A escolha não olha nada do jogo além do horário."
    ),
}


PRESSURE_V2_KEY = "pressure_next_goal_v2"
PRESSURE_V2_TARGET = 500
PRESSURE_V2_DEADLINE = PRESSURE_DEADLINE

# Aprovado pelo usuário em 25/11/2026, depois do plano Pro da API-Football. Mesmo índice e mesma medição do v1; muda a
# amostra (todos os jogos de 11 competições) e o tamanho, fixo, decidido antes de ver qualquer dado.
PRESSURE_V2: dict[str, Any] = {
    "key": PRESSURE_V2_KEY,
    "version": 2,
    "counts_in_n": True,
    "name": "A pressão prevê o próximo gol? (v2: todos os jogos de 11 competições)",
    "hypothesis": (
        "Quando um time tem 10+ pontos de pressão a mais que o outro (fotos até 2 min antes do gol), ele marca o "
        "próximo gol mais vezes do que o modelo ao vivo (força pelas odds pré-jogo e expulsões) previa."
    ),
    "competitions": sorted(STUDY_LEAGUES),
    "sample": (
        "Gols de todos os jogos encerrados coletados pela API-Football Pro nas 11 competições, com apito a partir do "
        "registro e odds pré-jogo (Pinnacle ou média das casas) para a força dos times; jogos sem odds ficam de fora "
        "(sem a força dos times, a pressão poderia só mostrar quem é melhor). Sem gols contra e pênaltis perdidos."
    ),
    "criterion": (
        f"Os primeiros {PRESSURE_V2_TARGET} gols qualificados, em ordem de horário; teste z unilateral com p < 0,05."
    ),
    "stop_rule": (
        f"Resultado só ao chegar a {PRESSURE_V2_TARGET} gols qualificados (tamanho fixo, sem olhar antes). Sem isso "
        "até 31/05/2027, inconclusivo."
    ),
    "weights": pressure_index.PRESSURE_WEIGHTS,
    "window_minutes": pressure_index.WINDOW_MINUTES,
    "half_life_minutes": pressure_index.HALF_LIFE_MINUTES,
    "min_gap": PRESSURE_MIN_GAP,
    "lookback_minutes": PRESSURE_LOOKBACK,
    "max_staleness_minutes": PRESSURE_MAX_STALENESS,
    "target_goals": PRESSURE_V2_TARGET,
    "deadline": PRESSURE_V2_DEADLINE.date().isoformat(),
    "note": "O v1 é um pedaço desta amostra: os dois não são provas independentes.",
}


class ObservationError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def protocol_hash(protocol: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(protocol, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def get(db: Session, user_id: uuid.UUID) -> Observation | None:
    return db.get(Observation, user_id)


def start(db: Session, user: User, now: datetime) -> Observation:
    """Congela o protocolo e começa a contar. Só uma observação por usuário; nada é apagado."""
    if get(db, user.id) is not None:
        raise ObservationError("already_started", "A observação já começou; o protocolo não pode ser trocado.")
    obs = Observation(
        user_id=user.id,
        started_at=now,
        min_end_at=now + timedelta(days=MIN_DAYS),
        protocol=PROTOCOL,
        protocol_hash=protocol_hash(PROTOCOL),
        auto_track=True,
    )
    db.add(obs)
    notifications.notify(
        db,
        user.id,
        "system",
        "Observação no papel iniciada",
        f"Protocolo congelado. Relatório final a partir de {_brasilia(obs.min_end_at)}.",
        "/observacao",
        now,
    )
    db.commit()
    return obs


def set_auto_track(db: Session, obs: Observation, active: bool) -> None:
    obs.auto_track = active
    db.commit()


def _brasilia(value: datetime) -> str:
    return as_utc(value).astimezone(risk.BRASILIA).strftime("%d/%m/%Y")


# --- Acompanhamento automático ----------------------------------------------------------------------------------------


def auto_track_candidate(db: Session, user_id: uuid.UUID, now: datetime) -> Match | None:
    """A regra do protocolo: o primeiro jogo com apito entre 2 e 20 minutos atrás, ainda não acompanhado."""
    tracked = select(LiveTrack.match_id).where(LiveTrack.user_id == user_id)
    rows = db.scalars(
        select(Match).where(
            Match.league.in_(AUTO_TRACK_LEAGUE_ORDER),
            Match.status.in_(("scheduled", "live")),
            Match.kickoff_utc <= now - AUTO_TRACK_FROM,
            Match.kickoff_utc >= now - AUTO_TRACK_UNTIL,
            Match.id.not_in(tracked),
        )
    ).all()
    if not rows:
        return None
    return min(rows, key=lambda m: (as_utc(m.kickoff_utc), AUTO_TRACK_LEAGUE_ORDER.index(m.league), m.id))


def auto_track(db: Session, settings: Settings, now: datetime) -> int:
    """Começa o acompanhamento automático onde a regra manda. Devolve quantos começou."""
    started = 0
    for obs in db.scalars(select(Observation).where(Observation.auto_track, Observation.finished_at.is_(None))):
        if live.active_tracks(db, obs.user_id):
            continue
        left = api_football.quota_left(db, now)
        if left is not None and left < AUTO_TRACK_MIN_QUOTA:
            continue
        try:
            load_secret(db, settings, API_FOOTBALL, obs.user_id)
        except MissingCredentialError:
            continue
        match = auto_track_candidate(db, obs.user_id, now)
        if match is None:
            continue
        try:
            live.start(db, obs.user_id, match.id, now)
            started += 1
        except live.LiveError:
            continue
    return started


# --- Teste da pressão -------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class PressureGoal:
    match_id: int
    minute: int
    scorer: str  # home | away
    pressure_home: float
    pressure_away: float
    p_home_next: float  # pelo modelo ao vivo, sem a pressão

    @property
    def gap(self) -> float:
        return self.pressure_home - self.pressure_away

    @property
    def qualified(self) -> bool:
        return abs(self.gap) >= PRESSURE_MIN_GAP

    @property
    def leader(self) -> str:
        return "home" if self.gap > 0 else "away"

    @property
    def leader_scored(self) -> bool:
        return self.scorer == self.leader

    @property
    def p_leader(self) -> float:
        return self.p_home_next if self.leader == "home" else 1.0 - self.p_home_next


def goal_pressure(
    snapshots: list[LiveSnapshot], events: list[LiveEvent], lambdas: tuple[float, float], match_id: int
) -> list[PressureGoal]:
    """Uma linha por gol, com a pressão medida só com fotos até 2 minutos antes dele (sem o próprio lance)."""
    result = []
    goals = [e for e in events if e.type == "Goal" and e.detail not in EXCLUDED_GOALS]
    for goal in goals:
        usable = [s for s in snapshots if s.minute <= goal.minute - PRESSURE_LOOKBACK]
        if len(usable) < 2 or goal.minute - usable[-1].minute > PRESSURE_MAX_STALENESS:
            continue
        series = pressure_index.series(pressure_index.snapshot_points(usable))
        if not series:
            continue
        last = series[-1]
        reds = [e for e in events if e.type == "Card" and "Red" in e.detail and e.minute < goal.minute]
        probs = live_model.probabilities(
            lambdas[0],
            lambdas[1],
            usable[-1].minute,
            usable[-1].home_goals,
            usable[-1].away_goals,
            red_home=sum(1 for e in reds if e.side == "home"),
            red_away=sum(1 for e in reds if e.side == "away"),
        )
        total = probs.next_goal_home + probs.next_goal_away
        p_home = probs.next_goal_home / total if total > 0 else 0.5
        result.append(PressureGoal(match_id, goal.minute, goal.side, last.home, last.away, p_home))
    return result


def pressure_sample(
    db: Session, user_id: uuid.UUID, since: datetime, source: str = live.API_FOOTBALL_SOURCE
) -> tuple[int, list[PressureGoal]]:
    """(jogos acompanhados no período, gols medidos). Só a fonte do protocolo: o v1 é da API-Football."""
    match_ids = sorted(
        set(
            db.scalars(
                select(LiveTrack.match_id).where(
                    LiveTrack.user_id == user_id,
                    LiveTrack.started_at >= since,
                    LiveTrack.status != "active",
                    LiveTrack.source == source,
                )
            )
        )
    )
    goals: list[PressureGoal] = []
    for match_id in match_ids:
        match = db.get(Match, match_id)
        if match is None:
            continue
        snaps = live.snapshots_of(db, match_id, source)
        events = live.events_of(db, match_id, source)
        lambdas, _ = live.prematch_lambdas(db, match)
        goals.extend(goal_pressure(snaps, events, lambdas, match_id))
    return len(match_ids), goals


def pressure_test(goals: list[PressureGoal]) -> dict[str, Any]:
    qualified = [g for g in goals if g.qualified]
    n = len(qualified)
    observed = sum(1 for g in qualified if g.leader_scored)
    expected = sum(g.p_leader for g in qualified)
    variance = sum(g.p_leader * (1 - g.p_leader) for g in qualified)
    z = (observed - expected) / math.sqrt(variance) if variance > 0 else None
    p_value = 1.0 - stats.normal_cdf(z) if z is not None else None
    return {
        "qualified": n,
        "observed_rate": observed / n if n else None,
        "expected_rate": expected / n if n else None,
        "z": z,
        "p_value": p_value,
    }


def pressure_section(db: Session, obs: Observation, now: datetime, final: bool) -> dict[str, Any]:
    games, goals = pressure_sample(db, obs.user_id, as_utc(obs.started_at))
    qualified = sum(1 for g in goals if g.qualified)
    after_min = now >= as_utc(obs.min_end_at)
    ready = (after_min and qualified >= PRESSURE_MIN_GOALS) or now >= PRESSURE_DEADLINE or final
    section: dict[str, Any] = {
        "games": games,
        "goals": len(goals),
        "qualified": qualified,
        "min_goals": PRESSURE_MIN_GOALS,
        "ready": ready,
        "result": None,
        "verdict": None,
    }
    if not ready:
        return section  # sem espiar: só o tamanho da amostra
    result = pressure_test(goals)
    section["result"] = result
    if qualified < PRESSURE_MIN_GOALS:
        section["verdict"] = "inconclusive"
    elif result["p_value"] is not None and result["p_value"] < PRESSURE_ALPHA:
        section["verdict"] = "approved"
    else:
        section["verdict"] = "rejected"
    return section


# --- Pressão v2 (registro próprio, depois do início da observação) ----------------------------------------------------


def registration(db: Session, user_id: uuid.UUID, key: str = PRESSURE_V2_KEY) -> ProtocolRegistration | None:
    return db.scalar(
        select(ProtocolRegistration).where(ProtocolRegistration.user_id == user_id, ProtocolRegistration.key == key)
    )


def register_pressure_v2(db: Session, user: User, now: datetime) -> ProtocolRegistration:
    """Congela o protocolo v2 com data e hash. Uma vez só; nada é trocado depois."""
    if registration(db, user.id) is not None:
        raise ObservationError("already_registered", "O protocolo v2 da pressão já foi registrado.")
    reg = ProtocolRegistration(
        user_id=user.id,
        key=PRESSURE_V2_KEY,
        registered_at=now,
        protocol=PRESSURE_V2,
        protocol_hash=protocol_hash(PRESSURE_V2),
    )
    db.add(reg)
    notifications.notify(
        db,
        user.id,
        "system",
        "Protocolo v2 da pressão registrado",
        f"Resultado só com {PRESSURE_V2_TARGET} gols qualificados. Soma 1 no N.",
        "/observacao",
        now,
    )
    db.commit()
    return reg


@dataclass(frozen=True)
class TimedGoal:
    at: datetime  # apito + minuto do gol: a ordem que define os primeiros 500
    goal: PressureGoal


def pressure_v2_sample(db: Session, since: datetime) -> tuple[int, int, list[TimedGoal]]:
    """(jogos medidos, jogos sem odds pré-jogo e fora, gols em ordem de horário). Só jogos encerrados da API-Football
    nas competições do protocolo, com apito a partir do registro."""
    with_snapshots = select(LiveSnapshot.match_id).where(LiveSnapshot.source == live.API_FOOTBALL_SOURCE).distinct()
    matches = db.scalars(
        select(Match)
        .where(
            Match.id.in_(with_snapshots),
            Match.league.in_(PRESSURE_V2["competitions"]),
            Match.kickoff_utc >= since,
            Match.status == "finished",
        )
        .order_by(Match.kickoff_utc, Match.id)
    ).all()
    games = without_odds = 0
    goals: list[TimedGoal] = []
    for match in matches:
        lambdas, label = live.prematch_lambdas(db, match)
        if lambdas == live_model.DEFAULT_LAMBDAS and label.startswith("média padrão"):
            without_odds += 1
            continue
        games += 1
        snaps = live.snapshots_of(db, match.id, live.API_FOOTBALL_SOURCE)
        events = live.events_of(db, match.id, live.API_FOOTBALL_SOURCE)
        kickoff = as_utc(match.kickoff_utc)
        goals.extend(
            TimedGoal(kickoff + timedelta(minutes=g.minute), g) for g in goal_pressure(snaps, events, lambdas, match.id)
        )
    goals.sort(key=lambda t: (t.at, t.goal.match_id))
    return games, without_odds, goals


def pressure_v2_section(db: Session, user_id: uuid.UUID, now: datetime) -> dict[str, Any]:
    reg = registration(db, user_id)
    if reg is None:
        return {"registered": False, "protocol": PRESSURE_V2}
    base = {
        "registered": True,
        "registered_at": as_utc(reg.registered_at).isoformat(),
        "protocol_hash": reg.protocol_hash,
        "protocol": reg.protocol,
        "target": int(reg.protocol["target_goals"]),
    }
    if reg.result is not None:
        return {**base, **reg.result}
    games, without_odds, goals = pressure_v2_sample(db, as_utc(reg.registered_at))
    qualified = [t.goal for t in goals if t.goal.qualified]
    target = int(reg.protocol["target_goals"])
    section: dict[str, Any] = {
        "games": games,
        "games_without_odds": without_odds,
        "goals": len(goals),
        "qualified": min(len(qualified), target),
        "ready": False,
        "result": None,
        "verdict": None,
    }
    deadline_passed = now >= PRESSURE_V2_DEADLINE
    if len(qualified) < target and not deadline_passed:
        return {**base, **section}  # sem espiar
    used = qualified[:target]
    result = pressure_test(used)
    if len(used) < target:
        verdict = "inconclusive"
    elif result["p_value"] is not None and result["p_value"] < PRESSURE_ALPHA:
        verdict = "approved"
    else:
        verdict = "rejected"
    section.update(ready=True, result=result, verdict=verdict, frozen_at=now.isoformat())
    reg.result, reg.finished_at = section, now  # congelado: novos jogos não mudam mais o resultado
    db.commit()
    return {**base, **section}


# --- Apostas no papel ---------------------------------------------------------------------------------------------


def _bets_block(db: Session, rows: list[tuple[PaperBet, Match]]) -> dict[str, Any]:
    settled = [(b, m) for b, m in rows if b.status == "settled"]
    stakes = np.array([b.stake for b, _ in settled], dtype=float)
    profits = np.array([b.profit or 0.0 for b, _ in settled], dtype=float)
    staked = float(stakes.sum())
    ci = stats.bootstrap_ratio_ci(profits, stakes) if len(settled) >= 10 else None
    clv: dict[str, dict[str, Any]] = {}
    for bet, match in rows:
        for reference, value in paper_betting.closing_clv(db, bet, match).items():
            clv.setdefault(reference, {"values": []})["values"].append(value)
    clv_out = {}
    for reference, data in clv.items():
        values = np.array(data["values"], dtype=float)
        test = stats.mean_test(values)
        clv_out[reference] = {
            "n": len(values),
            "mean": float(values.mean()),
            "p_value": test[1] if test else None,
        }
    return {
        "bets": len(rows),
        "open": sum(1 for b, _ in rows if b.status == "open"),
        "settled": len(settled),
        "won": sum(1 for b, _ in settled if (b.profit or 0) > 0),
        "staked": staked,
        "profit": float(profits.sum()),
        "roi": float(profits.sum() / staked) if staked > 0 else None,
        "roi_ci": list(ci) if ci else None,
        "clv": clv_out,
    }


def bets_section(db: Session, obs: Observation) -> dict[str, Any]:
    rows: list[tuple[PaperBet, Match]] = [
        (bet, match)
        for bet, match in db.execute(
            select(PaperBet, Match)
            .join(Match, Match.id == PaperBet.match_id)
            .where(PaperBet.user_id == obs.user_id, PaperBet.created_at >= as_utc(obs.started_at))
            .order_by(PaperBet.created_at)
        )
    ]
    origins = sorted({bet.origin for bet, _ in rows})
    by_origin = {origin: _bets_block(db, [r for r in rows if r[0].origin == origin]) for origin in origins}
    signals = int(
        db.scalar(
            select(func.count())
            .select_from(Signal)
            .where(Signal.user_id == obs.user_id, Signal.created_at >= as_utc(obs.started_at))
        )
        or 0
    )
    return {"all": _bets_block(db, rows), "by_origin": by_origin, "signals": signals}


# --- Alertas ---------------------------------------------------------------------------------------------------------


def alerts_section(db: Session, obs: Observation) -> list[dict[str, Any]]:
    out = []
    since = as_utc(obs.started_at)
    for rule in db.scalars(select(AlertRule).where(AlertRule.user_id == obs.user_id).order_by(AlertRule.id)):
        events = list(db.scalars(select(AlertEvent).where(AlertEvent.rule_id == rule.id, AlertEvent.at >= since)))
        evaluated = goals = 0
        expected = 0.0
        for e in events:
            match = db.get(Match, e.match_id)
            if match is None or match.status != "finished":
                continue
            evaluated += 1
            goals += int(
                bool(
                    db.scalar(
                        select(func.count())
                        .select_from(LiveEvent)
                        .where(
                            LiveEvent.match_id == e.match_id,
                            LiveEvent.type == "Goal",
                            LiveEvent.detail != "Missed Penalty",
                            LiveEvent.minute > e.minute,
                            LiveEvent.minute <= e.minute + alerts.FOLLOW_UP_MINUTES,
                        )
                    )
                )
            )
            (lh, la), _ = live.prematch_lambdas(db, match)
            window = min(alerts.FOLLOW_UP_MINUTES, max(0.0, live_model.MATCH_MINUTES - e.minute))
            expected += 1.0 - math.exp(-(lh + la) * window / live_model.MATCH_MINUTES)
        out.append(
            {
                "rule_id": rule.id,
                "name": rule.name,
                "active": rule.active,
                "alerts": len(events),
                "evaluated": evaluated,
                "goal_rate": goals / evaluated if evaluated else None,
                "expected_rate": expected / evaluated if evaluated else None,
            }
        )
    return out


# --- Relatório -------------------------------------------------------------------------------------------------------


def collection_section(db: Session) -> list[dict[str, Any]]:
    result = []
    for job in collection.JOBS:
        run = collection.last_run(db, job.name)
        result.append(
            {
                "name": job.name,
                "label": job.label,
                "every_hours": job.every.total_seconds() / 3600,
                "last_run_at": as_utc(run.last_run_at).isoformat() if run else None,
                "ok": run.ok if run else None,
                "detail": run.detail if run else None,
            }
        )
    return result


def report(db: Session, obs: Observation, now: datetime, final: bool = False) -> dict[str, Any]:
    started, min_end = as_utc(obs.started_at), as_utc(obs.min_end_at)
    return {
        "generated_at": now.isoformat(),
        "final": final,
        "days_elapsed": max(0, (now - started).days),
        "days_total": (min_end - started).days,
        "bets": bets_section(db, obs),
        "pressure": pressure_section(db, obs, now, final),
        "pressure_v2": pressure_v2_section(db, obs.user_id, now),
        "early_corners": _early_corners_section(db, obs.user_id, now),
        "pressure_odds": _pressure_odds_section(db, obs.user_id, now),
        "goal_signal": _goal_signal_section(db, obs.user_id, now),
        "line_value": _line_value_section(db, obs.user_id, now),
        "line_value_shots": _line_value_section(db, obs.user_id, now, kind="shots"),
        "line_value_team_corners": _line_value_section(db, obs.user_id, now, kind="team_corners"),
        "clv_early": _clv_early_section(db, obs.user_id, now),
        "slow_book": _slow_book_section(db, obs.user_id, now),
        "player_shots": _player_shots_section(db, obs.user_id, now),
        "user_method": _user_method_section(db, obs.user_id),
        "cards_journal": _cards_journal_section(db, obs.user_id),
        "popular": _popular_section(db, obs.user_id),
        "alerts": alerts_section(db, obs),
    }


def _popular_section(db: Session, user_id: uuid.UUID) -> dict[str, Any]:
    from intellisports.services import popular_protocol  # tardia: o protocolo usa este módulo

    return popular_protocol.section(db, user_id)


def _cards_journal_section(db: Session, user_id: uuid.UUID) -> dict[str, Any]:
    from intellisports.services import cards_journal_protocol  # tardia: o protocolo usa este módulo

    return cards_journal_protocol.section(db, user_id)


def _user_method_section(db: Session, user_id: uuid.UUID) -> dict[str, Any]:
    from intellisports.services import user_method  # tardia: o método usa este módulo

    return user_method.section_v2(db, user_id)


def _player_shots_section(db: Session, user_id: uuid.UUID, now: datetime) -> dict[str, Any]:
    from intellisports.services import player_props_protocol  # tardia: o protocolo usa este módulo

    return player_props_protocol.section(db, user_id, now)


def _slow_book_section(db: Session, user_id: uuid.UUID, now: datetime) -> dict[str, Any]:
    from intellisports.services import slow_book_protocol  # tardia: o protocolo usa este módulo

    return slow_book_protocol.section(db, user_id, now)


def _clv_early_section(db: Session, user_id: uuid.UUID, now: datetime) -> dict[str, Any]:
    from intellisports.services import clv_protocol  # tardia: o protocolo usa este módulo

    return clv_protocol.section(db, user_id, now)


def _early_corners_section(db: Session, user_id: uuid.UUID, now: datetime) -> dict[str, Any]:
    from intellisports.services import early_corners_protocol  # tardia: o protocolo usa este módulo

    return early_corners_protocol.section(db, user_id, now)


def _line_value_section(db: Session, user_id: uuid.UUID, now: datetime, kind: str = "cards") -> dict[str, Any]:
    from intellisports.services import line_value_protocol as lvp  # tardia: o protocolo usa este módulo

    spec = {"cards": lvp.CARDS, "shots": lvp.SHOTS, "team_corners": lvp.TEAM_CORNERS}[kind]
    return lvp.section(db, user_id, now, spec)


def _goal_signal_section(db: Session, user_id: uuid.UUID, now: datetime) -> dict[str, Any]:
    from intellisports.services import goal_signal_protocol  # tardia: o protocolo usa este módulo

    return goal_signal_protocol.section(db, user_id, now)


def _pressure_odds_section(db: Session, user_id: uuid.UUID, now: datetime) -> dict[str, Any]:
    from intellisports.services import pressure_odds_protocol  # tardia: o protocolo usa este módulo

    return pressure_odds_protocol.section(db, user_id, now)


def finish(db: Session, obs: Observation, now: datetime) -> dict[str, Any]:
    """Gera e congela o relatório final. Só depois da data mínima; uma vez gerado, não muda mais."""
    if obs.finished_at is not None:
        raise ObservationError("finished", "O relatório final já foi gerado.")
    if now < as_utc(obs.min_end_at):
        raise ObservationError(
            "too_soon", f"O relatório final só pode ser gerado a partir de {_brasilia(obs.min_end_at)}."
        )
    final = report(db, obs, now, final=True)
    obs.final_report, obs.finished_at, obs.auto_track = final, now, False
    notifications.notify(
        db,
        obs.user_id,
        "system",
        "Relatório final da observação gerado",
        "O relatório ficou congelado.",
        "/observacao",
        now,
    )
    db.commit()
    return final


def _pct(value: Any, digits: int = 1) -> str:
    return f"{float(value) * 100:+.{digits}f}%".replace(".", ",")


def verdict_of(sec: dict[str, Any]) -> tuple[str | None, str | None]:
    """Veredito e resumo em português de um estudo que já chegou à regra de parada (None antes disso)."""
    if not sec.get("ready"):
        return None, None
    raw_final, raw_result = sec.get("final"), sec.get("result")
    final: dict[str, Any] = raw_final if isinstance(raw_final, dict) else {}
    result: dict[str, Any] = raw_result if isinstance(raw_result, dict) else {}
    verdict = sec.get("verdict") or final.get("verdict") or result.get("verdict")
    summary = final.get("summary") or result.get("summary")
    if summary is None and "observed_rate" in result:
        observed = f"{float(result['observed_rate']) * 100:.1f}".replace(".", ",")
        expected = f"{float(result['expected_rate']) * 100:.1f}".replace(".", ",")
        p_value = f"{float(result['p_value']):.2f}".replace(".", ",")
        summary = (
            f"Em {result.get('qualified')} gols, quem marcou tinha mais pressão em {observed}% dos casos; a força "
            f"dos times previa {expected}% (p = {p_value}; exigido < 0,05)."
        )
    if summary is None and "clv" in final:
        p_clv = f"{float(final.get('p_value') or 0):.2f}".replace(".", ",")
        summary = (
            f"{final.get('entries')} entradas: CLV médio {_pct(final['clv'])} contra a Pinnacle sem margem "
            f"(p = {p_clv}), ROI {_pct(final.get('roi') or 0)}."
        )
    if summary is None and "mean_profit" in final:
        summary = f"{final.get('entries')} entradas: lucro médio {_pct(final['mean_profit'])} por entrada."
    return verdict, summary


def progress(rep: dict[str, Any]) -> list[dict[str, Any]]:
    """Andamento de cada protocolo, sem resultado: quanto falta para a regra de parada (para o Painel).

    Só números de coleta (jogos, gols qualificados, entradas): o resultado continua escondido até a regra de parada,
    como manda o pré-registro.
    """
    out: list[dict[str, Any]] = []

    def add(key: str, name: str, done: int, target: int, unit: str, tab: str, section: dict[str, Any] | None,
            detail: str = "", phase_started_at: str | None = None) -> None:  # fmt: skip
        sec = section or {}
        out.append(
            {
                "key": key,
                "name": name,
                "done": min(done, target),
                "target": target,
                "unit": unit,
                "detail": detail,
                "href": f"/observacao?aba={tab}",
                "registered_at": sec.get("registered_at"),
                # Estudo em duas fases (ajuste ou calibração, depois teste): o ritmo do teste conta do início da fase.
                "phase_started_at": phase_started_at,
                "code": (sec.get("protocol_hash") or "")[:8] or None,
                "ready": bool(sec.get("ready")),
                "verdict": verdict_of(sec)[0],
                "verdict_summary": verdict_of(sec)[1],
                "study_key": (sec.get("protocol") or {}).get("key"),
                "deadline": (sec.get("protocol") or {}).get("deadline"),
                "hypothesis": (sec.get("protocol") or {}).get("hypothesis"),
            }
        )

    out.append(
        {
            "key": "observation",
            "name": "Observação no papel (apostas e palpites)",
            "done": int(rep.get("days_elapsed") or 0),
            "target": int(rep.get("days_total") or 91),
            "unit": "dias",
            "detail": "relatório final só depois da data mínima",
            "href": "/observacao?aba=apostas",
            "registered_at": None,
            "code": None,
            "ready": bool(rep.get("final")),
            "study_key": None,
            "deadline": None,
            "hypothesis": "Apostas aprovadas pelo Agente de Risco e palpites manuais: CLV, ROI e acertos, descritivo.",
        }
    )
    pv2 = rep.get("pressure_v2") or {}
    if pv2.get("registered"):
        add("pressure_v2", "A pressão prevê o próximo gol? (v2)", int(pv2.get("qualified") or 0),
            int(pv2.get("target") or 500), "gols qualificados", "pressao", pv2,
            f"{pv2.get('games', 0)} jogos acompanhados")  # fmt: skip
    po = rep.get("pressure_odds") or {}
    if po.get("registered"):
        games = f"{po.get('games', 0)} jogos processados"
        add("pressure_odds", "Pressão contra a odd ao vivo do próximo gol", int(po.get("collected") or 0),
            int(po.get("target") or 300), "entradas", "pressao", po, games)  # fmt: skip
    gs = rep.get("goal_signal") or {}
    if gs.get("registered"):
        train, train_target = int(gs.get("train_games") or 0), int(gs.get("train_target") or 150)
        if train < train_target:
            add("goal_signal", "Quando o gol tende a sair (ajuste)", train, train_target, "jogos de ajuste",
                "pressao", gs, "o modelo é ajustado uma vez, com estes jogos")  # fmt: skip
        else:
            add("goal_signal", "Quando o gol tende a sair", int(gs.get("test_games") or 0),
                int(gs.get("test_target") or 300), "jogos de teste", "pressao", gs,
                phase_started_at=gs.get("fitted_at"))  # fmt: skip
    ec = rep.get("early_corners") or {}
    if ec.get("registered"):
        calib, calib_target = int(ec.get("calibration_games") or 0), int(ec.get("calibration_target") or 100)
        if calib < calib_target:
            add("early_corners", "Escanteio nos 10 primeiros minutos (calibração)", calib, calib_target,
                "jogos de calibração", "escanteios", ec, "sem apostas até fechar a calibração")  # fmt: skip
        else:
            add("early_corners", "Escanteio nos 10 primeiros minutos", int(ec.get("test_games") or 0),
                int(ec.get("test_target") or 300), "jogos de teste", "escanteios", ec,
                phase_started_at=(ec.get("calibration") or {}).get("frozen_at"))  # fmt: skip
    for key, name in (
        ("line_value", "Valor dos cartões contra a Pinnacle"),
        ("line_value_shots", "Valor dos chutes no gol contra a Bet365"),
        ("line_value_team_corners", "Valor dos escanteios por time contra a Pinnacle"),
    ):
        sec = rep.get(key) or {}
        if sec.get("registered"):
            pending = int(sec.get("pending") or 0)
            detail = f"{sec.get('games', 0)} jogos decididos" + (f", {pending} aguardando resultado" if pending else "")
            add(key, name, int(sec.get("collected") or 0), int(sec.get("target") or 300), "entradas", "linhas", sec,
                detail)  # fmt: skip
    clv = rep.get("clv_early") or {}
    if clv.get("registered"):
        pending = int(clv.get("pending") or 0)
        detail = f"{clv.get('games', 0)} jogos decididos" + (f", {pending} aguardando resultado" if pending else "")
        add("clv_early", "CLV do valor contra a Pinnacle, 24 a 48 h antes", int(clv.get("collected") or 0),
            int(clv.get("target") or 300), "entradas com fechamento", "linhas", clv, detail)  # fmt: skip
        out[-1]["href"] = "/entradas?origem=study&estudo=clv_early_pinnacle_v1&periodo=tudo"
    slow = rep.get("slow_book") or {}
    if slow.get("registered"):
        pending = int(slow.get("pending") or 0)
        detail = f"{slow.get('games', 0)} jogos decididos" + (f", {pending} aguardando resultado" if pending else "")
        add("slow_book", "Casa lenta contra a Pinnacle (todos os mercados)", int(slow.get("collected") or 0),
            int(slow.get("target") or 300), "entradas com fechamento", "linhas", slow, detail)  # fmt: skip
        out[-1]["href"] = "/entradas?origem=study&estudo=slow_book_pinnacle_v1&periodo=tudo"
    shots = rep.get("player_shots") or {}
    if shots.get("registered"):
        pending = int(shots.get("pending") or 0)
        detail = f"{shots.get('games', 0)} jogos decididos" + (f", {pending} aguardando resultado" if pending else "")
        add("player_shots", "Valor dos chutes do jogador contra a Bet365", int(shots.get("collected") or 0),
            int(shots.get("target") or 300), "entradas", "linhas", shots, detail)  # fmt: skip
    method = rep.get("user_method") or {}
    if method.get("registered"):
        pending = int(method.get("pending") or 0)
        detail = f"{method.get('games', 0)} jogos decididos" + (f", {pending} aguardando resultado" if pending else "")
        add("user_method", "Seu método (últimos 10 jogos), 400 entradas", int(method.get("collected") or 0),
            int(method.get("target") or 400), "entradas", "linhas", method, detail)  # fmt: skip
        out[-1]["href"] = "/diario-pre"
    cards = rep.get("cards_journal") or {}
    if cards.get("registered"):
        pending = int(cards.get("pending") or 0)
        detail = f"{cards.get('games', 0)} jogos decididos" + (f", {pending} aguardando resultado" if pending else "")
        add("cards_journal", "Diário de cartões contra a casa, 300 entradas", int(cards.get("collected") or 0),
            int(cards.get("target") or 300), "entradas decididas", "linhas", cards, detail)  # fmt: skip
        out[-1]["href"] = "/diario-pre"
    popular = rep.get("popular") or {}
    if popular.get("registered"):
        add("popular", "A favor dos times populares, contra a Pinnacle", int(popular.get("collected") or 0),
            int(popular.get("target") or 500), "jogos", "linhas", popular)  # fmt: skip
    return out
