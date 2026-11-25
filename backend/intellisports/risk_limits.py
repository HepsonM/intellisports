"""Tetos de risco da banca fixos no código (regra 4 do CLAUDE.md).

Mudar qualquer valor exige commit e teste. O usuário só pode **apertar** estes limites, nunca afrouxar. O Agente de
Risco (Fase 5) aplica todos, no backtest e nas apostas no papel, com o mesmo código.
"""

from dataclasses import dataclass

MAX_STAKE_FRACTION = 0.01  # 1% da banca por aposta, no máximo
MAX_KELLY_FRACTION = 0.25  # no máximo 1/4 de Kelly (e nunca acima de MAX_STAKE_FRACTION)
MAX_DAILY_LOSS = 0.03  # 3% de perda no dia (horário de Brasília) pausa novas apostas até o dia seguinte
MAX_DRAWDOWN = 0.15  # 15% de queda desde o pico pausa o sistema até o usuário revisar
MAX_BETS_PER_MARKET_PER_MATCH = 1  # uma aposta por mercado por jogo
MAX_ROUND_EXPOSURE = 0.05  # soma das apostas abertas numa rodada: no máximo 5% da banca
MIN_ODDS = 1.40  # abaixo disso, a margem come quase todo o valor possível
MAX_ODDS = 5.00  # acima disso, o viés favorito-zebra pesa contra quem aposta

# Fase 5 (apostas no papel):
MAX_ODDS_AGE_MINUTES = 30  # a aposta usa uma foto de odds de no máximo 30 minutos ("a odd do momento")
DRAWDOWN_REVIEW_DAYS = 7  # depois da pausa por queda, a revisão só fica disponível 7 dias depois (cabeça fria)
MIN_STAKE = 1.0  # aposta mínima, em reais fictícios: abaixo disso o Agente de Risco veta
MIN_INITIAL_BANKROLL = 100.0
MAX_INITIAL_BANKROLL = 1_000_000.0


class RiskLimitError(ValueError):
    """Parâmetro de risco fora do teto permitido."""


def _check_fraction(name: str, value: float, ceiling: float) -> float:
    if not 0 < value <= ceiling:
        raise RiskLimitError(f"{name} deve ficar entre 0 e {ceiling:.0%}.")
    return value


@dataclass(frozen=True)
class UserRiskLimits:
    """Limites escolhidos pelo usuário. Cada campo é validado contra o teto do código ao ser criado."""

    stake_fraction: float = MAX_STAKE_FRACTION
    kelly_fraction: float = MAX_KELLY_FRACTION
    daily_loss: float = MAX_DAILY_LOSS
    drawdown: float = MAX_DRAWDOWN
    round_exposure: float = MAX_ROUND_EXPOSURE
    min_odds: float = MIN_ODDS
    max_odds: float = MAX_ODDS

    def __post_init__(self) -> None:
        _check_fraction("A aposta máxima", self.stake_fraction, MAX_STAKE_FRACTION)
        _check_fraction("A fração de Kelly", self.kelly_fraction, MAX_KELLY_FRACTION)
        _check_fraction("A perda diária máxima", self.daily_loss, MAX_DAILY_LOSS)
        _check_fraction("A queda máxima", self.drawdown, MAX_DRAWDOWN)
        _check_fraction("A exposição por rodada", self.round_exposure, MAX_ROUND_EXPOSURE)
        if not MIN_ODDS <= self.min_odds < self.max_odds <= MAX_ODDS:
            raise RiskLimitError(
                f"A faixa de odds deve ficar dentro de {MIN_ODDS:.2f} a {MAX_ODDS:.2f}, com mínimo menor que o máximo."
            )

    def loosened_from(self, current: "UserRiskLimits") -> list[str]:
        """Campos em que estes limites são mais frouxos que `current` (aposta maior, perda maior, odds mais largas)."""
        upper = ("stake_fraction", "kelly_fraction", "daily_loss", "drawdown", "round_exposure", "max_odds")
        looser = [name for name in upper if getattr(self, name) > getattr(current, name) + 1e-12]
        if self.min_odds < current.min_odds - 1e-12:
            looser.append("min_odds")
        return looser
