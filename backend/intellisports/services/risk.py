"""Agente de Risco da banca: regras fixas e poder de veto sobre toda aposta no papel (regra 4 do CLAUDE.md).

É uma função pura: recebe a proposta de aposta e o estado da banca e devolve a decisão, com cada verificação
explicada em português. Nada aqui consulta o banco ou o relógio: quem chama entrega o estado e o horário, e os testes
conseguem reproduzir qualquer situação.

Ordem das verificações (a primeira que falha veta e encerra):
1. interruptores gerais: "Parar tudo" (kill switch), pausa voluntária, pausa por queda;
2. limites da banca: perda do dia e queda desde o pico;
3. regras da aposta: jogo ainda não começou, odd recente, faixa de odds, uma aposta por mercado por jogo;
4. tamanho: 1/4 de Kelly (ou aposta fixa, sem probabilidade de modelo), no máximo 1% da banca, reduzido para caber
   na exposição total. O tamanho pode ser reduzido, nunca aumentado, e não depende de ganhos ou perdas recentes
   além do saldo: depois de perder, a aposta só pode ficar menor (proibido "recuperar perdas").
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from intellisports.risk_limits import (
    DRAWDOWN_REVIEW_DAYS,
    MAX_ODDS_AGE_MINUTES,
    MIN_STAKE,
    UserRiskLimits,
)

BRASILIA = ZoneInfo("America/Sao_Paulo")
_EPSILON = 1e-9


@dataclass(frozen=True)
class BankrollState:
    balance: float  # banca inicial + lucro das apostas já liquidadas
    peak: float  # maior saldo desde o início (ou desde a última revisão de queda)
    day_start_balance: float  # saldo à 00:00 de hoje, no horário de Brasília
    open_stakes: float  # soma das apostas ainda abertas (dinheiro preso)
    now: datetime
    kill_switch: bool = False
    voluntary_pause_until: datetime | None = None
    drawdown_paused_at: datetime | None = None
    taken_markets: frozenset[tuple[int, str]] = frozenset()  # (jogo, mercado) que já têm aposta


@dataclass(frozen=True)
class BetProposal:
    match_id: int
    market: str
    line: float
    selection: str
    odd: float
    kickoff_utc: datetime
    odds_captured_at: datetime
    # Lucro esperado por unidade segundo um modelo aprovado. None = palpite manual: aposta fixa, sem Kelly.
    expected_profit: float | None = None


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str


@dataclass(frozen=True)
class RiskDecision:
    approved: bool
    stake: float
    checks: list[Check] = field(default_factory=list)

    @property
    def reasons(self) -> list[str]:
        return [c.detail for c in self.checks if not c.ok]


def pct(value: float, digits: int = 1) -> str:
    return f"{value:.{digits}%}".replace(".", ",")


def odd_text(value: float) -> str:
    return f"{value:.2f}".replace(".", ",")


def brl(value: float) -> str:
    text = f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {text}"


def daily_loss(state: BankrollState) -> float:
    if state.day_start_balance <= 0:
        return 0.0
    return max(0.0, 1 - state.balance / state.day_start_balance)


def drawdown(state: BankrollState) -> float:
    return max(0.0, 1 - state.balance / state.peak) if state.peak > 0 else 0.0


def next_brasilia_midnight(now: datetime) -> datetime:
    local = now.astimezone(BRASILIA)
    return (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)


def brasilia_day_start(now: datetime) -> datetime:
    return now.astimezone(BRASILIA).replace(hour=0, minute=0, second=0, microsecond=0)


def review_available_at(paused_at: datetime) -> datetime:
    return paused_at + timedelta(days=DRAWDOWN_REVIEW_DAYS)


def _when(moment: datetime) -> str:
    return moment.astimezone(BRASILIA).strftime("%d/%m às %H:%M")


def account_checks(state: BankrollState, limits: UserRiskLimits) -> list[Check]:
    """Verificações que não dependem da aposta: mostradas no painel da banca e repetidas em cada proposta.

    Devolve todas, mesmo depois de uma falha, para a tela mostrar o quadro completo.
    """
    checks = [
        Check("kill_switch", not state.kill_switch, '"Parar tudo" acionado: nenhuma aposta nova até você desligar.')
        if state.kill_switch
        else Check("kill_switch", True, '"Parar tudo" desligado.')
    ]
    paused = state.voluntary_pause_until is not None and state.voluntary_pause_until > state.now
    checks.append(
        Check("voluntary_pause", False, f"Pausa voluntária até {_when(state.voluntary_pause_until)}.")
        if paused and state.voluntary_pause_until is not None
        else Check("voluntary_pause", True, "Sem pausa voluntária.")
    )
    if state.drawdown_paused_at is not None:
        available = review_available_at(state.drawdown_paused_at)
        when = "já disponível" if available <= state.now else f"disponível a partir de {_when(available)}"
        checks.append(
            Check(
                "drawdown_pause",
                False,
                f"Pausado pela queda máxima desde {_when(state.drawdown_paused_at)}. Revisão {when}.",
            )
        )
    lost = daily_loss(state)
    if lost + _EPSILON >= limits.daily_loss:
        checks.append(
            Check(
                "daily_loss",
                False,
                f"Perda do dia de {pct(lost)} atingiu o limite de {pct(limits.daily_loss)}. Pausa obrigatória até "
                f"{_when(next_brasilia_midnight(state.now))}.",
            )
        )
    else:
        checks.append(Check("daily_loss", True, f"Perda do dia em {pct(lost)}, limite {pct(limits.daily_loss)}."))
    dd = drawdown(state)
    if state.drawdown_paused_at is None:
        if dd + _EPSILON >= limits.drawdown:
            checks.append(
                Check(
                    "drawdown",
                    False,
                    f"Queda de {pct(dd)} desde o pico atingiu o limite de {pct(limits.drawdown)}: sistema pausado.",
                )
            )
        else:
            checks.append(Check("drawdown", True, f"Queda desde o pico em {pct(dd)}, limite {pct(limits.drawdown)}."))
    exposure = state.open_stakes / state.balance if state.balance > 0 else 1.0
    checks.append(
        Check(
            "exposure",
            exposure + _EPSILON < limits.round_exposure,
            f"Apostas abertas somam {brl(state.open_stakes)} ({pct(exposure)} da banca), limite "
            f"{pct(limits.round_exposure)}.",
        )
    )
    return checks


def evaluate(proposal: BetProposal, state: BankrollState, limits: UserRiskLimits | None = None) -> RiskDecision:
    limits = limits or UserRiskLimits()
    checks: list[Check] = []

    def veto() -> RiskDecision:
        return RiskDecision(approved=False, stake=0.0, checks=checks)

    # 1 e 2. Interruptores e limites da banca (a exposição é tratada no tamanho, que pode ser reduzido).
    for check in account_checks(state, limits):
        if check.name == "exposure":
            continue
        checks.append(check)
        if not check.ok:
            return veto()

    # 3. Regras da aposta.
    if proposal.kickoff_utc <= state.now:
        checks.append(Check("kickoff", False, "O jogo já começou: só apostas pré-jogo nesta fase."))
        return veto()
    checks.append(Check("kickoff", True, f"Jogo começa {_when(proposal.kickoff_utc)}."))
    age = state.now - proposal.odds_captured_at
    if age > timedelta(minutes=MAX_ODDS_AGE_MINUTES) or age < -timedelta(minutes=1):
        checks.append(
            Check(
                "odds_age",
                False,
                f"A foto de odds tem {int(age.total_seconds() // 60)} minutos: atualize as odds (máximo "
                f"{MAX_ODDS_AGE_MINUTES} minutos, para registrar a odd do momento).",
            )
        )
        return veto()
    checks.append(Check("odds_age", True, f"Odd coletada há {max(0, int(age.total_seconds() // 60))} minutos."))
    band = f"{odd_text(limits.min_odds)} a {odd_text(limits.max_odds)}"
    if not limits.min_odds <= proposal.odd <= limits.max_odds:
        checks.append(Check("odds_range", False, f"Odd {odd_text(proposal.odd)} fora da faixa permitida ({band})."))
        return veto()
    checks.append(Check("odds_range", True, f"Odd {odd_text(proposal.odd)} dentro da faixa de {band}."))
    if (proposal.match_id, proposal.market) in state.taken_markets:
        checks.append(Check("one_per_market", False, "Já existe uma aposta neste mercado deste jogo (limite: 1)."))
        return veto()
    checks.append(Check("one_per_market", True, "Primeira aposta neste mercado deste jogo."))

    # 4. Tamanho.
    if proposal.expected_profit is None:
        fraction = limits.stake_fraction
        detail = f"Palpite sem probabilidade de modelo: aposta fixa de {pct(fraction)} da banca"
    else:
        if proposal.expected_profit <= 0:
            checks.append(Check("kelly", False, "Sem valor esperado positivo na odd atual: Kelly manda não apostar."))
            return veto()
        full_kelly = proposal.expected_profit / (proposal.odd - 1.0)
        fraction = min(limits.kelly_fraction * full_kelly, limits.stake_fraction)
        detail = (
            f"Kelly cheio de {pct(full_kelly)}; com {pct(limits.kelly_fraction, 0)} de Kelly e teto de "
            f"{pct(limits.stake_fraction)}, aposta de {pct(fraction, 2)} da banca"
        )
    wanted = fraction * state.balance
    budget = limits.round_exposure * state.balance - state.open_stakes
    stake = min(wanted, budget, state.balance - state.open_stakes)
    if stake + _EPSILON < MIN_STAKE:
        reason = (
            f"As apostas abertas ({brl(state.open_stakes)}) já ocupam a exposição máxima de "
            f"{pct(limits.round_exposure)} da banca."
            if budget < wanted
            else f"A aposta calculada ({brl(stake)}) fica abaixo do mínimo de {brl(MIN_STAKE)}."
        )
        checks.append(Check("stake", False, reason))
        return veto()
    stake = round(stake, 2)
    if stake + _EPSILON < wanted:
        detail += f", reduzida para {brl(stake)} para caber na exposição de {pct(limits.round_exposure)}"
    else:
        detail += f": {brl(stake)}"
    checks.append(Check("stake", True, detail + "."))
    return RiskDecision(approved=True, stake=stake, checks=checks)
