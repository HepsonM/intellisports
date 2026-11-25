"""Banca fictícia, apostas no papel, Agente de Risco e sinais do Modo Aprovação (Fase 5)."""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from intellisports.api.deps import DbDep, SettingsDep, UserDep, fail
from intellisports.models import Match, PaperBet, RiskEvent, Signal, Team, Trial, as_utc
from intellisports.risk_limits import (
    DRAWDOWN_REVIEW_DAYS,
    MAX_DAILY_LOSS,
    MAX_DRAWDOWN,
    MAX_INITIAL_BANKROLL,
    MAX_KELLY_FRACTION,
    MAX_ODDS,
    MAX_ODDS_AGE_MINUTES,
    MAX_ROUND_EXPOSURE,
    MAX_STAKE_FRACTION,
    MIN_INITIAL_BANKROLL,
    MIN_ODDS,
    MIN_STAKE,
)
from intellisports.services import automation, paper_betting, risk, signals

router = APIRouter(prefix="/api/betting", tags=["betting"])


def _now() -> datetime:
    return datetime.now(UTC)


# --- Modelos de resposta --------------------------------------------------------------------------------------------


class CheckView(BaseModel):
    name: str
    ok: bool
    detail: str


class LimitsView(BaseModel):
    stake_fraction: float
    kelly_fraction: float
    daily_loss: float
    drawdown: float
    round_exposure: float
    min_odds: float
    max_odds: float


class CurvePoint(BaseModel):
    at: datetime
    balance: float


class ClvSummary(BaseModel):
    reference: str
    n: int
    mean: float


class BankrollView(BaseModel):
    initial: float
    balance: float
    profit: float
    roi: float | None
    open_stakes: float
    open_bets: int
    settled_bets: int
    hit_rate: float | None
    peak: float
    daily_loss: float
    drawdown: float
    can_bet: bool
    kill_switch: bool
    auto_mode: bool
    drawdown_paused_at: datetime | None
    review_available_at: datetime | None
    can_review: bool
    checks: list[CheckView]
    limits: LimitsView
    ceilings: LimitsView
    clv: list[ClvSummary]
    curve: list[CurvePoint]
    can_change_initial: bool
    min_initial: float = MIN_INITIAL_BANKROLL
    max_initial: float = MAX_INITIAL_BANKROLL
    min_stake: float = MIN_STAKE
    odds_max_age_minutes: int = MAX_ODDS_AGE_MINUTES
    review_days: int = DRAWDOWN_REVIEW_DAYS


class BetView(BaseModel):
    id: uuid.UUID
    match_id: int
    league: str
    home: str
    away: str
    kickoff_utc: datetime
    created_at: datetime
    origin: str
    market: str
    line: float
    selection: str
    odd: float
    odds_captured_at: datetime
    expected_profit: float | None
    stake: float
    status: str
    outcome: str | None
    profit: float | None
    settled_at: datetime | None
    home_goals: int | None
    away_goals: int | None
    clv: dict[str, float]
    checks: list[CheckView]


class EventView(BaseModel):
    at: datetime
    kind: str
    detail: str


class BetRequestBody(BaseModel):
    match_id: int
    market: str
    line: float = 0.0
    selection: str


class PreviewView(BaseModel):
    approved: bool
    stake: float
    odd: float
    odds_captured_at: datetime
    checks: list[CheckView]
    potential_profit: float


class InitialBody(BaseModel):
    amount: float = Field(gt=0)


class KillSwitchBody(BaseModel):
    active: bool


class SignalView(BaseModel):
    id: uuid.UUID
    trial_id: uuid.UUID
    trial_name: str
    match_id: int
    league: str
    home: str
    away: str
    kickoff_utc: datetime
    created_at: datetime
    market: str
    line: float
    selection: str
    odd: float
    odds_captured_at: datetime
    model_probability: float | None
    market_probability: float | None
    expected_profit: float
    explanation: str
    status: str
    decided_at: datetime | None
    veto_reasons: list[str]


class ComponentView(BaseModel):
    id: uuid.UUID
    name: str
    kind: str
    leagues: list[str]
    markets: list[str]


class SignalsView(BaseModel):
    components: list[ComponentView]
    trials_registered: int
    signals: list[SignalView]


class GenerateView(BaseModel):
    components: int
    matches: int
    created: int
    notes: list[str]


# --- Auxiliares -----------------------------------------------------------------------------------------------------


def _limits_view(limits: Any) -> LimitsView:
    return LimitsView(
        stake_fraction=limits.stake_fraction,
        kelly_fraction=limits.kelly_fraction,
        daily_loss=limits.daily_loss,
        drawdown=limits.drawdown,
        round_exposure=limits.round_exposure,
        min_odds=limits.min_odds,
        max_odds=limits.max_odds,
    )


CEILINGS = LimitsView(
    stake_fraction=MAX_STAKE_FRACTION,
    kelly_fraction=MAX_KELLY_FRACTION,
    daily_loss=MAX_DAILY_LOSS,
    drawdown=MAX_DRAWDOWN,
    round_exposure=MAX_ROUND_EXPOSURE,
    min_odds=MIN_ODDS,
    max_odds=MAX_ODDS,
)


def _checks(checks: list[risk.Check] | list[dict[str, Any]]) -> list[CheckView]:
    return [CheckView(**c) if isinstance(c, dict) else CheckView(name=c.name, ok=c.ok, detail=c.detail) for c in checks]


def _raise(error: paper_betting.BettingError) -> None:
    invalid = status.HTTP_422_UNPROCESSABLE_CONTENT
    codes = {
        "not_found": status.HTTP_404_NOT_FOUND,
        "invalid_selection": invalid,
        "invalid_limits": invalid,
        "invalid_amount": invalid,
    }
    fail(codes.get(error.code, status.HTTP_409_CONFLICT), error.code, error.message)


def _bets_with_matches(db: Session, user_id: uuid.UUID) -> list[tuple[PaperBet, Match, str, str]]:
    home, away = aliased(Team), aliased(Team)
    return [
        (bet, match, h, a)
        for bet, match, h, a in db.execute(
            select(PaperBet, Match, home.name, away.name)
            .join(Match, Match.id == PaperBet.match_id)
            .join(home, home.id == Match.home_team_id)
            .join(away, away.id == Match.away_team_id)
            .where(PaperBet.user_id == user_id)
            .order_by(PaperBet.created_at.desc())
        ).all()
    ]


def _bankroll_view(db: Session, user: Any, now: datetime) -> BankrollView:
    bankroll = paper_betting.get_bankroll(db, user.id)
    paper_betting.settle(db, user.id, now)
    limits = paper_betting.limits_of(bankroll)
    state = paper_betting.state(db, user, bankroll, now)
    checks = risk.account_checks(state, limits)
    rows = _bets_with_matches(db, user.id)
    settled = sorted(
        ((as_utc(bet.settled_at), bet) for bet, *_ in rows if bet.status != "open" and bet.settled_at is not None),
        key=lambda item: (item[0], as_utc(item[1].created_at)),
    )
    staked = sum(b.stake for _, b in settled if b.status == "settled")
    total_profit = sum(b.profit or 0.0 for _, b in settled)
    decided = [b for _, b in settled if b.status == "settled" and b.outcome != "devolvida"]
    curve = [CurvePoint(at=as_utc(bankroll.created_at), balance=bankroll.initial)]
    running = bankroll.initial
    for settled_at, bet in settled:
        running += bet.profit or 0.0
        curve.append(CurvePoint(at=settled_at, balance=round(running, 2)))
    clv: dict[str, list[float]] = {}
    for bet, match, *_ in rows:
        for reference, value in paper_betting.closing_clv(db, bet, match).items():
            clv.setdefault(reference, []).append(value)
    paused_at = state.drawdown_paused_at
    has_bets = bool(rows)
    return BankrollView(
        initial=bankroll.initial,
        balance=round(state.balance, 2),
        profit=round(total_profit, 2),
        roi=total_profit / staked if staked else None,
        open_stakes=round(state.open_stakes, 2),
        open_bets=sum(1 for bet, *_ in rows if bet.status == "open"),
        settled_bets=len(settled),
        hit_rate=sum(1 for b in decided if (b.profit or 0) > 0) / len(decided) if decided else None,
        peak=round(state.peak, 2),
        daily_loss=risk.daily_loss(state),
        drawdown=risk.drawdown(state),
        can_bet=all(c.ok for c in checks),
        kill_switch=bankroll.kill_switch,
        auto_mode=bankroll.auto_mode,
        drawdown_paused_at=paused_at,
        review_available_at=risk.review_available_at(paused_at) if paused_at else None,
        can_review=paused_at is not None and risk.review_available_at(paused_at) <= now,
        checks=_checks(checks),
        limits=_limits_view(limits),
        ceilings=CEILINGS,
        clv=[
            ClvSummary(reference=ref, n=len(values), mean=sum(values) / len(values))
            for ref in paper_betting.CLV_REFERENCES
            if (values := clv.get(ref))
        ],
        curve=curve,
        can_change_initial=not has_bets,
    )


# --- Banca ----------------------------------------------------------------------------------------------------------


@router.get("/bankroll")
def get_bankroll(user: UserDep, db: DbDep) -> BankrollView:
    return _bankroll_view(db, user, _now())


@router.post("/bankroll/initial")
def set_initial(body: InitialBody, user: UserDep, db: DbDep) -> BankrollView:
    now = _now()
    try:
        paper_betting.set_initial(db, paper_betting.get_bankroll(db, user.id), body.amount, now)
    except paper_betting.BettingError as error:
        _raise(error)
    return _bankroll_view(db, user, now)


@router.post("/bankroll/kill-switch")
def kill_switch(body: KillSwitchBody, user: UserDep, db: DbDep) -> BankrollView:
    now = _now()
    paper_betting.set_kill_switch(db, paper_betting.get_bankroll(db, user.id), body.active, now)
    return _bankroll_view(db, user, now)


@router.put("/bankroll/limits")
def update_limits(body: LimitsView, user: UserDep, db: DbDep) -> BankrollView:
    now = _now()
    try:
        paper_betting.update_limits(db, user, paper_betting.get_bankroll(db, user.id), body.model_dump(), now)
    except paper_betting.BettingError as error:
        _raise(error)
    return _bankroll_view(db, user, now)


@router.post("/bankroll/review")
def review(user: UserDep, db: DbDep) -> BankrollView:
    now = _now()
    try:
        paper_betting.review_drawdown(db, user, paper_betting.get_bankroll(db, user.id), now)
    except paper_betting.BettingError as error:
        _raise(error)
    return _bankroll_view(db, user, now)


@router.get("/events")
def events(user: UserDep, db: DbDep) -> list[EventView]:
    return [
        EventView(at=as_utc(e.at), kind=e.kind, detail=e.detail)
        for e in db.scalars(
            select(RiskEvent).where(RiskEvent.user_id == user.id).order_by(RiskEvent.at.desc()).limit(50)
        )
    ]


class AutoModeBody(BaseModel):
    active: bool


@router.post("/bankroll/auto-mode")
def auto_mode(body: AutoModeBody, user: UserDep, db: DbDep) -> BankrollView:
    """Liga ou desliga o Modo Automático (aprova sinais pendentes sozinho, sempre no papel e pelo Agente de Risco)."""
    now = _now()
    automation.set_auto_mode(db, user.id, body.active, now)
    return _bankroll_view(db, user, now)


class ComponentStatusView(BaseModel):
    trial_id: uuid.UUID
    name: str
    status: str
    checked_at: datetime | None
    bets_with_closing: int | None
    mean_clv: float | None


@router.get("/components")
def components(user: UserDep, db: DbDep) -> list[ComponentStatusView]:
    """Componentes aprovados no Avaliador e o estado do monitor de drift (CLV das apostas no papel)."""
    result = []
    for trial, _ in signals.approved_components(db, user.id, include_disabled=True):
        row = automation.component_status(db, trial.id)
        report = row.last_report or {}
        result.append(
            ComponentStatusView(
                trial_id=trial.id,
                name=trial.name,
                status=row.status,
                checked_at=as_utc(row.checked_at) if row.checked_at else None,
                bets_with_closing=report.get("bets_with_closing"),
                mean_clv=report.get("mean_clv"),
            )
        )
    db.commit()
    return result


@router.post("/components/{trial_id}/reenable")
def reenable(trial_id: uuid.UUID, user: UserDep, db: DbDep) -> dict[str, str]:
    try:
        row = automation.reenable(db, user.id, trial_id, _now())
    except paper_betting.BettingError as error:
        _raise(error)
    return {"status": row.status}


# --- Apostas --------------------------------------------------------------------------------------------------------


@router.get("/bets")
def list_bets(user: UserDep, db: DbDep) -> list[BetView]:
    paper_betting.settle(db, user.id, _now())
    return [
        BetView(
            id=bet.id,
            match_id=match.id,
            league=match.league,
            home=home,
            away=away,
            kickoff_utc=as_utc(match.kickoff_utc),
            created_at=as_utc(bet.created_at),
            origin=bet.origin,
            market=bet.market,
            line=bet.line,
            selection=bet.selection,
            odd=bet.odd,
            odds_captured_at=as_utc(bet.odds_captured_at),
            expected_profit=bet.expected_profit,
            stake=bet.stake,
            status=bet.status,
            outcome=bet.outcome,
            profit=bet.profit,
            settled_at=as_utc(bet.settled_at) if bet.settled_at else None,
            home_goals=match.home_goals,
            away_goals=match.away_goals,
            clv=paper_betting.closing_clv(db, bet, match),
            checks=_checks(bet.risk_checks),
        )
        for bet, match, home, away in _bets_with_matches(db, user.id)
    ]


def _request(body: BetRequestBody) -> paper_betting.BetRequest:
    return paper_betting.BetRequest(body.match_id, body.market, body.line, body.selection)


@router.post("/bets/preview")
def preview(body: BetRequestBody, user: UserDep, db: DbDep) -> PreviewView:
    """O que o Agente de Risco decidiria agora, sem registrar nada."""
    try:
        decision, odd, captured_at, _ = paper_betting.evaluate(db, user, _request(body), _now())
    except paper_betting.BettingError as error:
        _raise(error)
    return PreviewView(
        approved=decision.approved,
        stake=decision.stake,
        odd=odd,
        odds_captured_at=captured_at,
        checks=_checks(decision.checks),
        potential_profit=round(decision.stake * (odd - 1), 2),
    )


@router.post("/bets", status_code=status.HTTP_201_CREATED)
def place_bet(body: BetRequestBody, user: UserDep, db: DbDep, settings: SettingsDep) -> dict[str, Any]:
    """Palpite manual no papel: odd da foto mais recente, tamanho e veto do Agente de Risco."""
    try:
        bet = paper_betting.place(db, user, _request(body), _now(), settings.betting_mode)
    except paper_betting.BettingError as error:
        _raise(error)
    except paper_betting.BetVetoedError as vetoed:
        fail(status.HTTP_409_CONFLICT, "vetoed", "Vetada pelo Agente de Risco: " + " ".join(vetoed.decision.reasons))
    return {"id": str(bet.id), "stake": bet.stake, "odd": bet.odd}


# --- Sinais (Modo Aprovação) ----------------------------------------------------------------------------------------


@router.get("/signals")
def list_signals(user: UserDep, db: DbDep) -> SignalsView:
    now = _now()
    signals.expire(db, user.id, now)
    home, away = aliased(Team), aliased(Team)
    rows = db.execute(
        select(Signal, Match, home.name, away.name, Trial.name)
        .join(Match, Match.id == Signal.match_id)
        .join(home, home.id == Match.home_team_id)
        .join(away, away.id == Match.away_team_id)
        .join(Trial, Trial.id == Signal.trial_id)
        .where(Signal.user_id == user.id)
        .order_by(Signal.created_at.desc())
        .limit(100)
    ).all()
    components = signals.approved_components(db, user.id)
    registered = len(list(db.scalars(select(Trial.id).where(Trial.user_id == user.id, Trial.counts_in_n))))
    return SignalsView(
        components=[
            ComponentView(
                id=trial.id,
                name=trial.name,
                kind=trial.kind,
                leagues=config.leagues,
                markets=list(config.betting.markets),
            )
            for trial, config in components
        ],
        trials_registered=registered,
        signals=[
            SignalView(
                id=s.id,
                trial_id=s.trial_id,
                trial_name=trial_name,
                match_id=m.id,
                league=m.league,
                home=h,
                away=a,
                kickoff_utc=as_utc(m.kickoff_utc),
                created_at=as_utc(s.created_at),
                market=s.market,
                line=s.line,
                selection=s.selection,
                odd=s.odd,
                odds_captured_at=as_utc(s.odds_captured_at),
                model_probability=s.model_probability,
                market_probability=s.market_probability,
                expected_profit=s.expected_profit,
                explanation=s.explanation,
                status=s.status,
                decided_at=as_utc(s.decided_at) if s.decided_at else None,
                veto_reasons=list(s.veto_reasons or []),
            )
            for s, m, h, a, trial_name in rows
        ],
    )


@router.post("/signals/generate")
def generate_signals(user: UserDep, db: DbDep) -> GenerateView:
    result = signals.generate(db, user, _now())
    return GenerateView(
        components=result.components, matches=result.matches, created=result.created, notes=result.notes
    )


def _own_signal(db: Session, user_id: uuid.UUID, signal_id: uuid.UUID) -> Signal:
    signal = db.get(Signal, signal_id)
    if signal is None or signal.user_id != user_id:
        fail(status.HTTP_404_NOT_FOUND, "not_found", "Sinal não encontrado.")
    return signal


@router.post("/signals/{signal_id}/approve")
def approve_signal(signal_id: uuid.UUID, user: UserDep, db: DbDep, settings: SettingsDep) -> dict[str, Any]:
    signal = _own_signal(db, user.id, signal_id)
    try:
        bet = signals.approve(db, user, signal, _now(), settings.betting_mode)
    except paper_betting.BettingError as error:
        _raise(error)
    except paper_betting.BetVetoedError as vetoed:
        fail(status.HTTP_409_CONFLICT, "vetoed", "Vetada pelo Agente de Risco: " + " ".join(vetoed.decision.reasons))
    return {"id": str(bet.id), "stake": bet.stake, "odd": bet.odd}


@router.post("/signals/{signal_id}/reject", status_code=status.HTTP_204_NO_CONTENT)
def reject_signal(signal_id: uuid.UUID, user: UserDep, db: DbDep) -> None:
    signal = _own_signal(db, user.id, signal_id)
    try:
        signals.reject(db, signal, _now())
    except paper_betting.BettingError as error:
        _raise(error)
