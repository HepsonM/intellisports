"""Modo Automático (no papel) e monitor dos componentes em operação (Fase 8).

**Modo Automático:** faz sozinho o que o usuário faria no Modo Aprovação, ou seja, aprova os sinais pendentes. Cada
um passa pelo Agente de Risco: tamanho, vetos e "Parar tudo" valem igual. Ele não coleta odds nem gera sinais (isso
gasta créditos e continua no clique do usuário). Nunca sai do papel: `place` confere o modo de novo antes de gravar.

**Monitor (drift):** um componente aprovado no Avaliador só continua ligado enquanto as apostas no papel dele
mantiverem valor. A cada verificação (no máximo uma por dia), olha o CLV das últimas apostas dele com fechamento já
importado; com pelo menos 30, CLV médio negativo em duas verificações seguidas desliga o componente (regra 6: o que
não prova fica desligado). Ele só volta com ação do usuário.
"""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.config import Settings
from intellisports.models import Bankroll, ComponentStatus, Match, PaperBet, Signal, Trial, User, as_utc
from intellisports.services import notifications, paper_betting, risk, signals

MIN_BETS_FOR_DRIFT = 30
RECENT_BETS = 100
CHECK_EVERY = timedelta(hours=24)
CONSECUTIVE_TO_DISABLE = 2


def set_auto_mode(db: Session, user_id: uuid.UUID, active: bool, now: datetime) -> Bankroll:
    bankroll = paper_betting.get_bankroll(db, user_id)
    if bankroll.auto_mode != active:
        bankroll.auto_mode, bankroll.auto_mode_changed_at = active, now
        paper_betting.log_event(
            db,
            user_id,
            "auto_mode_on" if active else "auto_mode_off",
            "Sinais pendentes passam a ser aprovados sozinhos, sempre pelo Agente de Risco."
            if active
            else "Sinais voltam a esperar a sua aprovação.",
            now,
        )
        db.commit()
    return bankroll


def run_auto(db: Session, app_settings: Settings, now: datetime) -> int:
    """Aprova os sinais pendentes de quem ligou o Modo Automático. Devolve quantas apostas foram registradas."""
    placed = 0
    for bankroll in db.scalars(select(Bankroll).where(Bankroll.auto_mode.is_(True))):
        if bankroll.kill_switch:
            continue
        user = db.get(User, bankroll.user_id)
        if user is None:
            continue
        signals.expire(db, user.id, now)
        pending = list(
            db.scalars(
                select(Signal).where(Signal.user_id == user.id, Signal.status == "pending").order_by(Signal.created_at)
            )
        )
        for signal in pending:
            try:
                bet = signals.approve(db, user, signal, now, app_settings.betting_mode)
            except (paper_betting.BettingError, paper_betting.BetVetoedError):
                continue  # o sinal fica vetado, com o motivo; o veto já vira notificação de risco
            notifications.notify(
                db,
                user.id,
                "bet",
                "Aposta registrada pelo Modo Automático",
                f"{risk.brl(bet.stake)} à odd {risk.odd_text(bet.odd)}, no papel.",
                "/banca",
                now,
            )
            db.commit()
            placed += 1
    return placed


def component_status(db: Session, trial_id: uuid.UUID) -> ComponentStatus:
    row = db.get(ComponentStatus, trial_id)
    if row is None:
        row = ComponentStatus(trial_id=trial_id, status="active", worse_streak=0, last_report={})
        db.add(row)
        db.flush()
    return row


def recent_clv(db: Session, user_id: uuid.UUID, trial_id: uuid.UUID) -> list[float]:
    """CLV contra a Pinnacle (ou a média, sem Pinnacle) das últimas apostas do componente com fechamento."""
    rows = db.execute(
        select(PaperBet, Match)
        .join(Signal, Signal.id == PaperBet.signal_id)
        .join(Match, Match.id == PaperBet.match_id)
        .where(PaperBet.user_id == user_id, Signal.trial_id == trial_id, PaperBet.status == "settled")
        .order_by(PaperBet.created_at.desc())
        .limit(RECENT_BETS)
    ).all()
    values = []
    for bet, match in rows:
        clv = paper_betting.closing_clv(db, bet, match)
        value = clv.get("pinnacle", clv.get("market_avg"))
        if value is not None:
            values.append(value)
    return values


def check_components(db: Session, now: datetime, force: bool = False) -> list[ComponentStatus]:
    checked = []
    for trial in db.scalars(select(Trial).where(Trial.counts_in_n)):
        if not any(t.id == trial.id for t, _ in signals.approved_components(db, trial.user_id, include_disabled=True)):
            continue
        row = component_status(db, trial.id)
        if row.status == "disabled":
            continue
        if not force and row.checked_at is not None and now - as_utc(row.checked_at) < CHECK_EVERY:
            continue
        values = recent_clv(db, trial.user_id, trial.id)
        mean = sum(values) / len(values) if values else None
        row.checked_at = now
        row.last_report = {"bets_with_closing": len(values), "mean_clv": mean}
        if len(values) < MIN_BETS_FOR_DRIFT or mean is None:
            row.worse_streak = 0
        elif mean < 0:
            row.worse_streak += 1
        else:
            row.worse_streak = 0
        if row.worse_streak >= CONSECUTIVE_TO_DISABLE:
            row.status, row.changed_at = "disabled", now
            notifications.notify(
                db,
                trial.user_id,
                "ml",
                f"Componente desligado: {trial.name}",
                f"CLV médio de {mean:+.2%} nas últimas {len(values)} apostas, em duas verificações seguidas. "
                "Ele parou de gerar sinais; só volta se você religar.",
                "/apostas",
                now,
            )
        checked.append(row)
    db.commit()
    return checked


def reenable(db: Session, user_id: uuid.UUID, trial_id: uuid.UUID, now: datetime) -> ComponentStatus:
    trial = db.get(Trial, trial_id)
    if trial is None or trial.user_id != user_id:
        raise paper_betting.BettingError("not_found", "Componente não encontrado.")
    row = component_status(db, trial_id)
    row.status, row.worse_streak, row.changed_at = "active", 0, now
    db.commit()
    return row
