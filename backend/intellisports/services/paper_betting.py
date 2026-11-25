"""Banca fictícia e apostas no papel: estado da banca, registro, liquidação e CLV.

- **Registro:** a odd é sempre a da foto mais recente (média das casas, o mesmo preço do Avaliador), nunca digitada.
  Toda aposta passa pelo Agente de Risco (`services/risk.py`) na hora de gravar, e o modo papel é conferido de novo.
- **Liquidação:** pelo placar final do calendário (football-data.org), com a mesma conta do Avaliador
  (`evaluation/settlement.py`). Jogo cancelado devolve a aposta; adiado continua aberto.
- **Queda:** depois de cada liquidação, o pico é atualizado; a queda máxima grava a pausa, que só sai com a revisão,
  7 dias depois.
- **CLV:** contra o fechamento do histórico (Pinnacle pela OddsPapi; Betfair e média pelo football-data.co.uk),
  calculado na consulta. Fica vazio até o fechamento ser importado.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from intellisports.config import assert_paper_mode
from intellisports.evaluation.settlement import SELECTIONS, outcome_label, profit
from intellisports.models import Bankroll, Match, OddsQuote, PaperBet, RiskEvent, User, as_utc
from intellisports.risk_limits import (
    DRAWDOWN_REVIEW_DAYS,
    MAX_INITIAL_BANKROLL,
    MIN_INITIAL_BANKROLL,
    RiskLimitError,
    UserRiskLimits,
)
from intellisports.services import notifications, risk
from intellisports.services.odds_math import fair_probabilities, plausible_market
from intellisports.services.the_odds_api import latest_book

DEFAULT_INITIAL = 1000.0
PRICE_SOURCE = "market_avg"
CLV_REFERENCES = ("pinnacle", "betfair_exchange", "market_avg")


class BettingError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class BetVetoedError(Exception):
    def __init__(self, decision: risk.RiskDecision) -> None:
        super().__init__("vetada")
        self.decision = decision


@dataclass(frozen=True)
class BetRequest:
    match_id: int
    market: str
    line: float
    selection: str


RISK_TITLES = {
    "kill_switch_on": '"Parar tudo" acionado',
    "kill_switch_off": '"Parar tudo" desligado',
    "drawdown_pause": "Banca pausada pela queda máxima",
    "drawdown_review": "Revisão da queda feita",
    "veto": "Aposta vetada pelo Agente de Risco",
    "auto_mode_on": "Modo Automático ligado",
    "auto_mode_off": "Modo Automático desligado",
}


def log_event(db: Session, user_id: uuid.UUID, kind: str, detail: str, now: datetime) -> None:
    db.add(RiskEvent(user_id=user_id, at=now, kind=kind, detail=detail))
    if kind in RISK_TITLES:
        notifications.notify(db, user_id, "risk", RISK_TITLES[kind], detail, "/banca", now)


def get_bankroll(db: Session, user_id: uuid.UUID) -> Bankroll:
    """A banca do usuário; criada na primeira consulta com R$ 1.000 fictícios."""
    bankroll = db.get(Bankroll, user_id)
    if bankroll is None:
        bankroll = Bankroll(user_id=user_id, initial=DEFAULT_INITIAL, peak_balance=DEFAULT_INITIAL, limits={})
        db.add(bankroll)
        db.commit()
    return bankroll


def limits_of(bankroll: Bankroll) -> UserRiskLimits:
    try:
        return UserRiskLimits(**bankroll.limits)
    except (TypeError, RiskLimitError):
        return UserRiskLimits()  # limite gravado inválido (teto apertado depois): vale o teto do código


def _settled_profit(db: Session, user_id: uuid.UUID, before: datetime | None = None) -> float:
    query = select(func.coalesce(func.sum(PaperBet.profit), 0.0)).where(
        PaperBet.user_id == user_id, PaperBet.status != "open"
    )
    if before is not None:
        query = query.where(PaperBet.settled_at < before)
    return float(db.scalar(query) or 0.0)


def balance(db: Session, bankroll: Bankroll) -> float:
    return bankroll.initial + _settled_profit(db, bankroll.user_id)


def open_bets(db: Session, user_id: uuid.UUID) -> list[PaperBet]:
    return list(db.scalars(select(PaperBet).where(PaperBet.user_id == user_id, PaperBet.status == "open")))


def state(db: Session, user: User, bankroll: Bankroll, now: datetime) -> risk.BankrollState:
    current = balance(db, bankroll)
    day_start = bankroll.initial + _settled_profit(db, user.id, before=risk.brasilia_day_start(now))
    taken = {
        (m, k) for m, k in db.execute(select(PaperBet.match_id, PaperBet.market).where(PaperBet.user_id == user.id))
    }
    return risk.BankrollState(
        balance=current,
        peak=max(bankroll.peak_balance, current),
        day_start_balance=day_start,
        open_stakes=sum(b.stake for b in open_bets(db, user.id)),
        now=now,
        kill_switch=bankroll.kill_switch,
        voluntary_pause_until=as_utc(user.paused_until) if user.paused_until else None,
        drawdown_paused_at=as_utc(bankroll.drawdown_paused_at) if bankroll.drawdown_paused_at else None,
        taken_markets=frozenset(taken),
    )


def update_peak_and_pause(db: Session, bankroll: Bankroll, now: datetime) -> None:
    """Atualiza o pico e grava a pausa por queda quando o limite é atingido. Sem commit."""
    current = balance(db, bankroll)
    bankroll.peak_balance = max(bankroll.peak_balance, current)
    limits = limits_of(bankroll)
    dd = 1 - current / bankroll.peak_balance if bankroll.peak_balance > 0 else 0.0
    if bankroll.drawdown_paused_at is None and dd + 1e-9 >= limits.drawdown:
        bankroll.drawdown_paused_at = now
        log_event(
            db,
            bankroll.user_id,
            "drawdown_pause",
            f"Queda de {risk.pct(dd)} desde o pico ({risk.brl(bankroll.peak_balance)}) atingiu o limite de "
            f"{risk.pct(limits.drawdown)}. Sistema pausado; revisão em {DRAWDOWN_REVIEW_DAYS} dias.",
            now,
        )


def settle(db: Session, user_id: uuid.UUID, now: datetime) -> int:
    """Liquida as apostas abertas de jogos encerrados ou cancelados. Faz commit. Devolve quantas liquidou."""
    rows = db.execute(
        select(PaperBet, Match)
        .join(Match, Match.id == PaperBet.match_id)
        .where(PaperBet.user_id == user_id, PaperBet.status == "open")
    ).all()
    settled = 0
    for bet, match in rows:
        if match.status == "cancelled":
            bet.status, bet.outcome, bet.profit, bet.settled_at = "void", "devolvida", 0.0, now
        elif match.status == "finished" and match.home_goals is not None and match.away_goals is not None:
            unit = profit(bet.market, bet.line, bet.selection, bet.odd, match.home_goals, match.away_goals)
            bet.profit = round(bet.stake * unit, 2)
            bet.outcome = outcome_label(bet.market, bet.line, bet.selection, match.home_goals, match.away_goals)
            bet.status, bet.settled_at = "settled", now
        else:
            continue
        settled += 1
        notifications.notify(
            db,
            user_id,
            "bet",
            f"Aposta liquidada: {bet.outcome}",
            f"Lucro de {risk.brl(bet.profit or 0.0)} (aposta de {risk.brl(bet.stake)} à odd {risk.odd_text(bet.odd)}).",
            "/banca",
            now,
        )
    if settled:
        db.flush()
        bankroll = db.get(Bankroll, user_id)
        if bankroll is not None:
            update_peak_and_pause(db, bankroll, now)
        db.commit()
    return settled


def current_price(db: Session, request: BetRequest) -> tuple[float, datetime, Match]:
    match = db.get(Match, request.match_id)
    if match is None:
        raise BettingError("not_found", "Jogo não encontrado.")
    if request.market not in SELECTIONS or request.selection not in SELECTIONS[request.market]:
        raise BettingError("invalid_selection", "Mercado ou seleção inválidos.")
    snapshot = latest_book(db, match.id)
    if snapshot is None:
        raise BettingError("no_odds", "Este jogo ainda não tem foto de odds. Atualize as odds da liga.")
    captured_at, book = snapshot
    prices = book.get((PRICE_SOURCE, request.market, float(request.line)))
    if not prices or request.selection not in prices:
        raise BettingError("no_odds", "A foto de odds mais recente não tem esta linha. Atualize as odds da liga.")
    return prices[request.selection], captured_at, match


def evaluate(
    db: Session, user: User, request: BetRequest, now: datetime, expected_profit: float | None = None
) -> tuple[risk.RiskDecision, float, datetime, Match]:
    bankroll = get_bankroll(db, user.id)
    settle(db, user.id, now)
    odd, captured_at, match = current_price(db, request)
    proposal = risk.BetProposal(
        match_id=match.id,
        market=request.market,
        line=request.line,
        selection=request.selection,
        odd=odd,
        kickoff_utc=as_utc(match.kickoff_utc),
        odds_captured_at=captured_at,
        expected_profit=expected_profit,
    )
    decision = risk.evaluate(proposal, state(db, user, bankroll, now), limits_of(bankroll))
    return decision, odd, captured_at, match


def place(
    db: Session,
    user: User,
    request: BetRequest,
    now: datetime,
    betting_mode: str,
    origin: str = "manual",
    signal_id: uuid.UUID | None = None,
    expected_profit: float | None = None,
) -> PaperBet:
    """Registra a aposta no papel se o Agente de Risco aprovar. Veto vira BetVetoedError (e fica no histórico)."""
    assert_paper_mode(betting_mode)  # defesa em profundidade: a configuração já recusa outro modo ao subir
    decision, odd, captured_at, _ = evaluate(db, user, request, now, expected_profit)
    if not decision.approved:
        log_event(db, user.id, "veto", "; ".join(decision.reasons), now)
        db.commit()
        raise BetVetoedError(decision)
    bet = PaperBet(
        user_id=user.id,
        match_id=request.match_id,
        created_at=now,
        origin=origin,
        signal_id=signal_id,
        market=request.market,
        line=request.line,
        selection=request.selection,
        odd=odd,
        price_source=PRICE_SOURCE,
        odds_captured_at=captured_at,
        expected_profit=expected_profit,
        stake=decision.stake,
        balance_before=balance(db, get_bankroll(db, user.id)),
        risk_checks=[{"name": c.name, "ok": c.ok, "detail": c.detail} for c in decision.checks],
        status="open",
    )
    db.add(bet)
    db.commit()
    return bet


def closing_clv(db: Session, bet: PaperBet, match: Match) -> dict[str, float]:
    """CLV da aposta contra o fechamento (sem margem) de cada referência disponível: odd / odd justa − 1."""
    kickoff = as_utc(match.kickoff_utc)
    prices: dict[str, dict[str, float]] = {}
    for quote in db.scalars(
        select(OddsQuote).where(
            OddsQuote.match_id == match.id,
            OddsQuote.kickoff_utc == kickoff,
            OddsQuote.phase == "closing",
            OddsQuote.market == bet.market,
            OddsQuote.line == bet.line,
            OddsQuote.bookmaker.in_(CLV_REFERENCES),
        )
    ):
        prices.setdefault(quote.bookmaker, {})[quote.selection] = float(quote.price)
    result: dict[str, float] = {}
    selections = list(SELECTIONS[bet.market])
    for reference, book in prices.items():
        if set(book) != set(selections) or not plausible_market(reference, [book[s] for s in selections]):
            continue
        fair = dict(zip(selections, fair_probabilities([book[s] for s in selections]), strict=True))
        result[reference] = bet.odd * fair[bet.selection] - 1.0
    return result


def set_initial(db: Session, bankroll: Bankroll, amount: float, now: datetime) -> None:
    has_bets = db.scalar(select(func.count()).select_from(PaperBet).where(PaperBet.user_id == bankroll.user_id))
    if has_bets:
        raise BettingError(
            "has_bets", "A banca inicial só pode ser escolhida antes da primeira aposta (senão o histórico muda)."
        )
    if not MIN_INITIAL_BANKROLL <= amount <= MAX_INITIAL_BANKROLL:
        raise BettingError(
            "invalid_amount",
            f"A banca inicial deve ficar entre {risk.brl(MIN_INITIAL_BANKROLL)} e {risk.brl(MAX_INITIAL_BANKROLL)}.",
        )
    bankroll.initial = bankroll.peak_balance = round(amount, 2)
    log_event(db, bankroll.user_id, "initial", f"Banca inicial definida em {risk.brl(bankroll.initial)}.", now)
    db.commit()


def set_kill_switch(db: Session, bankroll: Bankroll, active: bool, now: datetime) -> None:
    if bankroll.kill_switch == active:
        return
    bankroll.kill_switch, bankroll.kill_switch_changed_at = active, now
    log_event(
        db,
        bankroll.user_id,
        "kill_switch_on" if active else "kill_switch_off",
        '"Parar tudo" acionado.' if active else '"Parar tudo" desligado.',
        now,
    )
    db.commit()


def review_drawdown(db: Session, user: User, bankroll: Bankroll, now: datetime) -> None:
    """Encerra a pausa por queda depois do prazo de cabeça fria. O pico volta para o saldo atual."""
    if bankroll.drawdown_paused_at is None:
        raise BettingError("not_paused", "A banca não está pausada por queda.")
    available = risk.review_available_at(as_utc(bankroll.drawdown_paused_at))
    if now < available:
        raise BettingError(
            "too_soon",
            f"A revisão só fica disponível em {available.astimezone(risk.BRASILIA).strftime('%d/%m às %H:%M')}.",
        )
    current = balance(db, bankroll)
    log_event(
        db,
        user.id,
        "drawdown_review",
        f"Revisão feita. Pico anterior {risk.brl(bankroll.peak_balance)}; novo pico de referência {risk.brl(current)}.",
        now,
    )
    bankroll.drawdown_paused_at, bankroll.reviewed_at, bankroll.peak_balance = None, now, current
    db.commit()


def update_limits(db: Session, user: User, bankroll: Bankroll, values: dict[str, Any], now: datetime) -> UserRiskLimits:
    """Troca os limites do usuário (sempre dentro dos tetos). Afrouxar não vale durante nenhuma pausa."""
    try:
        new = UserRiskLimits(**values)
    except RiskLimitError as error:
        raise BettingError("invalid_limits", str(error)) from None
    current = limits_of(bankroll)
    looser = new.loosened_from(current)
    blocked = [
        c for c in risk.account_checks(state(db, user, bankroll, now), current) if not c.ok and c.name != "exposure"
    ]
    if looser and blocked:
        raise BettingError(
            "paused",
            "Durante uma pausa ou com um limite atingido, os limites só podem ser apertados: afrouxar agora seria "
            "contornar a pausa.",
        )
    bankroll.limits = {
        "stake_fraction": new.stake_fraction,
        "kelly_fraction": new.kelly_fraction,
        "daily_loss": new.daily_loss,
        "drawdown": new.drawdown,
        "round_exposure": new.round_exposure,
        "min_odds": new.min_odds,
        "max_odds": new.max_odds,
    }
    log_event(db, user.id, "limits", "Limites alterados" + (" (afrouxados)" if looser else " (apertados)") + ".", now)
    db.commit()
    return new
