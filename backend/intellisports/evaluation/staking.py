"""Escolha e tamanho das apostas no backtest, dentro dos tetos de `risk_limits.py`.

Por aposta valem os tetos do código: no máximo 1% da banca, no máximo 1/4 de Kelly, odds de 1,40 a 5,00 e uma aposta
por mercado por jogo. As pausas por perda diária e por queda chegam com o Agente de Risco (Fase 5), no mesmo motor.

Regras de escolha:
- `value` (padrão): aposta quando o lucro esperado pelo modelo passa de `min_edge` (ex.: 3%). É a única regra que
  pode virar estratégia candidata.
- `pick`: aposta na seleção que o modelo indicou (regras que não estimam probabilidade, como o contexto da tabela).
  Também pode virar estratégia candidata.
- `favorite`, `longshot`, `home`: sempre o favorito, sempre a zebra, sempre o mandante. Só para **controle**: mostram
  o que o mercado cobra de quem aposta sem vantagem (e o viés favorito-zebra).
"""

from dataclasses import dataclass, field
from typing import Literal

from intellisports.evaluation.dataset import MatchInfo, OddsBook
from intellisports.evaluation.forecast import Forecast
from intellisports.evaluation.settlement import SELECTIONS
from intellisports.risk_limits import UserRiskLimits

SelectionRule = Literal["value", "pick", "favorite", "longshot", "home"]
Staking = Literal["flat", "kelly"]
# A "máxima do mercado" não entra: ela soma menos de 100% em 45% dos jogos (preços velhos e casas obscuras) e faria
# qualquer backtest parecer lucrativo.
PRICE_SOURCES = ("market_avg", "pinnacle", "bet365", "best_named")
# "best_named": a melhor odd entre casas grandes e nomeadas (não a máxima do mercado, que mistura preços velhos de
# casas obscuras), seleção a seleção, na mesma foto de sexta/terça. Usada no teste da "casa lenta contra a Pinnacle".
NAMED_BOOKS = ("bet365", "williamhill", "betvictor", "betandwin")


@dataclass(frozen=True)
class BettingConfig:
    markets: tuple[str, ...] = ("1x2",)
    price_source: str = "market_avg"
    rule: SelectionRule = "value"
    min_edge: float = 0.03
    staking: Staking = "flat"
    limits: UserRiskLimits = field(default_factory=UserRiskLimits)
    # Momento do preço: "pre_closing" (sexta/terça, o padrão) ou "closing" (no apito; o motor decide na hora do jogo).
    price_phase: Literal["pre_closing", "closing"] = "pre_closing"

    def __post_init__(self) -> None:
        if self.price_source not in PRICE_SOURCES:
            raise ValueError(f"Fonte de preço inválida: {self.price_source}.")
        if not set(self.markets) <= set(SELECTIONS):
            raise ValueError("Mercado inválido.")
        if self.rule == "value" and not 0 <= self.min_edge < 1:
            raise ValueError("A folga mínima precisa ficar entre 0% e 100%.")


@dataclass(frozen=True)
class BetDecision:
    market: str
    line: float
    selection: str
    odd: float
    stake: float
    expected_profit: float | None  # por unidade, segundo o modelo
    model_probability: float | None


def _kelly_fraction(expected_profit: float, odd: float) -> float:
    """Kelly cheio para uma aposta de lucro esperado `ev` por unidade: f* = ev / (odd − 1)."""
    return max(0.0, expected_profit / (odd - 1.0))


def stake_for(
    config: BettingConfig, expected_profit: float | None, odd: float, bankroll: float, initial: float
) -> float:
    limits = config.limits
    if config.staking == "flat" or expected_profit is None:
        return limits.stake_fraction * initial
    fraction = min(limits.kelly_fraction * _kelly_fraction(expected_profit, odd), limits.stake_fraction)
    return fraction * bankroll


def decide(
    config: BettingConfig,
    info: MatchInfo,
    forecast: Forecast | None,
    bankroll: float,
    initial: float,
    closing: OddsBook | None = None,
) -> list[BetDecision]:
    """No máximo uma aposta por mercado neste jogo, com a odd disponível no momento da decisão.

    Com `price_phase = closing`, o preço é o de fechamento, entregue pelo motor na hora do jogo (o modelo nunca o vê).
    """
    limits = config.limits
    decisions: list[BetDecision] = []
    prices_at_decision = (closing or {}) if config.price_phase == "closing" else info.pre_closing
    for market in config.markets:
        if config.price_source == "best_named":
            named = [
                (line, prices)
                for (book, m, line), prices in prices_at_decision.items()
                if book in NAMED_BOOKS and m == market and set(prices) == set(SELECTIONS[market])
            ]
            best: dict[str, float] = {}
            for _, prices in named:
                for selection, odd in prices.items():
                    best[selection] = max(best.get(selection, 0.0), odd)
            books = [(named[0][0], best)] if named else []
        else:
            books = [
                (line, prices)
                for (book, m, line), prices in prices_at_decision.items()
                if book == config.price_source and m == market
            ]
        if not books:
            continue
        line, prices = books[0]  # o football-data.co.uk tem uma linha por mercado e momento
        if set(prices) != set(SELECTIONS[market]):
            continue
        candidates: list[tuple[float, str, float, float | None, float | None]] = []
        for selection, odd in prices.items():
            if not limits.min_odds <= odd <= limits.max_odds:
                continue
            ev = forecast.expected_profit(market, line, selection, odd) if forecast else None
            prob = forecast.probability(market, line, selection) if forecast else None
            if config.rule == "value":
                if ev is None or ev < config.min_edge:
                    continue
                score = ev
            elif config.rule == "pick":
                if forecast is None or forecast.picks.get(market) != selection:
                    continue
                score = 0.0
            elif config.rule == "favorite":
                score = -odd
            elif config.rule == "longshot":
                score = odd
            else:  # home
                if selection not in ("home",):
                    continue
                score = 0.0
            candidates.append((score, selection, odd, ev, prob))
        if not candidates:
            continue
        _, selection, odd, ev, prob = max(candidates)
        stake = stake_for(config, ev, odd, bankroll, initial)
        if stake > 0:
            decisions.append(BetDecision(market, line, selection, odd, stake, ev, prob))
    return decisions
