"""Conta de odds: probabilidade implícita, margem (overround) e remoção da margem.

Remover a margem transforma as odds de uma casa na probabilidade "justa" que ela atribui a cada resultado. É o
baseline do projeto (regra 6): um modelo só tem valor se for melhor que essa probabilidade.

Três métodos, porque a casa não distribui a margem por igual entre os resultados:
- **proporcional** (multiplicativo): divide cada probabilidade implícita pela soma. Simples; trata o favorito e a
  zebra igual.
- **Shin:** supõe uma fração de apostadores com informação privilegiada; a casa se protege cobrando mais nas zebras.
  Tira mais margem das odds altas.
- **power:** eleva as probabilidades implícitas a um expoente k até a soma dar 1. Também tira mais das zebras.

Na prática, os três diferem pouco no favorito e mais na zebra. O viés favorito-zebra (as zebras pagam pior do que
deveriam) é o motivo de Shin e power existirem.
"""

import math
from collections.abc import Sequence
from typing import Literal

from scipy.optimize import brentq

DevigMethod = Literal["proportional", "shin", "power"]
DEVIG_METHODS: tuple[DevigMethod, ...] = ("proportional", "shin", "power")


class InvalidOddsError(ValueError):
    """Odd decimal inválida (precisa ser maior que 1)."""


def implied_probability(odd: float) -> float:
    """1 / odd. Ainda inclui a margem da casa."""
    if not odd > 1.0:
        raise InvalidOddsError(f"Odd decimal inválida: {odd!r}.")
    return 1.0 / odd


def overround(odds: Sequence[float]) -> float:
    """Soma das probabilidades implícitas menos 1. Ex.: 2,10 / 3,40 / 3,60 -> 0,048 (margem de 4,8%)."""
    if len(odds) < 2:
        raise InvalidOddsError("Um mercado precisa de ao menos dois resultados.")
    return sum(implied_probability(odd) for odd in odds) - 1.0


# Faixa plausível da soma das probabilidades implícitas de um mercado completo. Medido no histórico (22/11/2026):
# nas casas reais a soma fica entre ~1,01 e ~1,13; abaixo de 1 só aparecem erros da fonte (ex.: a média do mercado
# no handicap de 2025/26 com o visitante a 4,32 e o mandante a 1,97, soma 0,74). Na Betfair (preço entre
# apostadores) a soma fica perto de 1. A "máxima do mercado" fica fora: ela junta casas diferentes e preços velhos,
# e soma menos de 1 em 45% dos jogos, por isso não serve como preço de aposta.
PLAUSIBLE_OVERROUND = (1.0, 1.20)
PLAUSIBLE_OVERROUND_EXCHANGE = (0.995, 1.20)
EXCHANGES = frozenset({"betfair_exchange"})
NOT_A_BOOKMAKER = frozenset({"market_max"})


def plausible_market(bookmaker: str, odds: Sequence[float]) -> bool:
    """O mercado completo de uma casa é plausível? Fora da faixa, é erro de dado e não pode entrar em conta nenhuma."""
    if bookmaker in NOT_A_BOOKMAKER:
        return True  # não é usado como preço nem como referência; não há faixa que faça sentido
    try:
        total = sum(implied_probability(odd) for odd in odds)
    except InvalidOddsError:
        return False
    low, high = PLAUSIBLE_OVERROUND_EXCHANGE if bookmaker in EXCHANGES else PLAUSIBLE_OVERROUND
    return low <= total <= high


def _proportional(implied: list[float]) -> list[float]:
    total = sum(implied)
    return [p / total for p in implied]


def _shin(implied: list[float]) -> list[float]:
    total = sum(implied)
    if total <= 1.0:
        # Sem margem (exchange ou arbitragem): não há o que proteger; o proporcional é a resposta.
        return _proportional(implied)

    def probabilities(z: float) -> list[float]:
        return [(math.sqrt(z * z + 4 * (1 - z) * p * p / total) - z) / (2 * (1 - z)) for p in implied]

    z = brentq(lambda z: sum(probabilities(z)) - 1.0, 0.0, 0.999)
    return probabilities(z)


def _power(implied: list[float]) -> list[float]:
    if abs(sum(implied) - 1.0) < 1e-12:
        return list(implied)
    k = brentq(lambda k: sum(p**k for p in implied) - 1.0, 1e-3, 100.0)
    fair = [p**k for p in implied]
    total = sum(fair)
    return [p / total for p in fair]


def fair_probabilities(odds: Sequence[float], method: DevigMethod = "proportional") -> list[float]:
    """Probabilidades sem a margem, na mesma ordem das odds. Somam 1."""
    implied = [implied_probability(odd) for odd in odds]
    if len(implied) < 2:
        raise InvalidOddsError("Um mercado precisa de ao menos dois resultados.")
    if method == "proportional":
        return _proportional(implied)
    if method == "shin":
        return _shin(implied)
    if method == "power":
        return _power(implied)
    raise ValueError(f"Método de remoção de margem desconhecido: {method!r}.")


def fair_odds(odds: Sequence[float], method: DevigMethod = "proportional") -> list[float]:
    """Odds justas (sem margem): 1 / probabilidade justa."""
    return [1.0 / p for p in fair_probabilities(odds, method)]
