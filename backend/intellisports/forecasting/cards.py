"""Cartões esperados num jogo (molde `counts`): times, faltas feitas e sofridas, árbitro e confronto direto.

Alvo: cartões na conta da casa (amarelo 1, vermelho 2; ver `alerts.CARD_POINTS`). Avaliado em walk-forward em
`scripts/evaluate_count_model.py`: ~3% melhor que a média da liga, com o árbitro como fator mais forte. Ainda sem
prova de valor contra a odd (exige pré-registro).
"""

from intellisports.forecasting.counts import (
    CountGame,
    RefereeNames,
    Row,
    matrix,
    negbin_over,
    poisson_over,
)
from intellisports.forecasting.counts import build_rows as _build_rows
from intellisports.forecasting.counts import features as _features

AUX = "fouls"
FEATURES = _features(AUX, referee=True)
CardGame = CountGame  # campos: home_n/away_n = cartões; home_aux/away_aux = faltas

__all__ = [
    "FEATURES",
    "CardGame",
    "RefereeNames",
    "Row",
    "build_rows",
    "card_points",
    "matrix",
    "negbin_over",
    "poisson_over",
]


def card_points(yellow: int, red: int) -> int:
    return yellow + 2 * red


def build_rows(games: list[CountGame]) -> list[Row]:
    return _build_rows(games, AUX, referee=True)
