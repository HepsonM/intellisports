"""Modelos de controle: servem para provar que o motor não inventa lucro, não para achar valor.

- `MarketModel`: a probabilidade do próprio mercado, sem margem, no momento da decisão. É o baseline: um modelo
  de verdade precisa ser melhor que ele.
- `NoisyMarketModel`: o mercado com ruído aleatório. Gera muitas "oportunidades" falsas. O esperado é perder a
  margem e ter CLV negativo: se o motor mostrasse lucro aqui, estaria errado.
"""

import math

import numpy as np

from intellisports.evaluation.dataset import MatchInfo, MatchResult
from intellisports.evaluation.forecast import Forecast
from intellisports.evaluation.settlement import SELECTIONS
from intellisports.services.odds_math import DevigMethod, fair_probabilities


class MarketModel:
    def __init__(self, bookmaker: str = "market_avg", method: DevigMethod = "proportional") -> None:
        self.bookmaker = bookmaker
        self.method = method

    def _market(self, match: MatchInfo) -> dict[tuple[str, float], dict[str, float]]:
        probabilities: dict[tuple[str, float], dict[str, float]] = {}
        for (bookmaker, market, line), prices in match.pre_closing.items():
            selections = SELECTIONS[market]
            if bookmaker != self.bookmaker or set(prices) != set(selections):
                continue
            fair = fair_probabilities([prices[s] for s in selections], self.method)
            probabilities[(market, line)] = dict(zip(selections, fair, strict=True))
        return probabilities

    def predict(self, match: MatchInfo) -> Forecast | None:
        probabilities = self._market(match)
        return Forecast(probabilities=probabilities) if probabilities else None

    def update(self, result: MatchResult) -> None:
        """O mercado não aprende com o histórico: a informação já está no preço."""


class NoisyMarketModel(MarketModel):
    def __init__(
        self, bookmaker: str = "market_avg", method: DevigMethod = "proportional", noise: float = 0.15, seed: int = 7
    ) -> None:
        super().__init__(bookmaker, method)
        self.noise = noise
        self.seed = seed

    def predict(self, match: MatchInfo) -> Forecast | None:
        rng = np.random.default_rng(self.seed * 1_000_003 + match.id)  # reprodutível por jogo
        noisy: dict[tuple[str, float], dict[str, float]] = {}
        for key, probs in self._market(match).items():
            weights = {s: p * math.exp(float(rng.normal(0.0, self.noise))) for s, p in probs.items()}
            total = sum(weights.values())
            noisy[key] = {s: w / total for s, w in weights.items()}
        return Forecast(probabilities=noisy) if noisy else None
