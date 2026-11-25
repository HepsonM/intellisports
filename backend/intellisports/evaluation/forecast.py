"""A previsão de um modelo para um jogo e o lucro esperado de cada aposta a partir dela.

Um modelo pode prever de dois jeitos:
- **matriz de placares** (Poisson, Dixon-Coles): P(mandante faz i gols e visitante faz j). Dela sai qualquer mercado,
  inclusive o handicap asiático de quarto e as linhas inteiras com devolução, liquidando cada placar.
- **probabilidades por mercado** (Elo, o próprio mercado): P(cada seleção) num mercado e numa linha. Para linhas com
  devolução, é a probabilidade "efetiva": a que torna a odd justa 1/p.
"""

from dataclasses import dataclass, field

import numpy as np

from intellisports.evaluation.settlement import SELECTIONS, outcome_grids

MarketKey = tuple[str, float]  # (mercado, linha)


@dataclass(frozen=True)
class Forecast:
    probabilities: dict[MarketKey, dict[str, float]] = field(default_factory=dict)
    score_matrix: np.ndarray | None = None  # [i, j] = P(placar i × j)
    # Seleção indicada por uma regra que não estima probabilidade (ex.: contexto da tabela): mercado -> seleção.
    picks: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for market, selection in self.picks.items():
            if selection not in SELECTIONS.get(market, ()):
                raise ValueError(f"Indicação inválida: {market}/{selection}.")
        for (market, _), probs in self.probabilities.items():
            if set(probs) != set(SELECTIONS[market]):
                raise ValueError(f"Previsão incompleta no mercado {market}.")
            if abs(sum(probs.values()) - 1.0) > 1e-6 or min(probs.values()) < 0:
                raise ValueError(f"As probabilidades do mercado {market} precisam somar 1.")
        if self.score_matrix is not None:
            if self.score_matrix.ndim != 2 or self.score_matrix.min() < 0:
                raise ValueError("Matriz de placares inválida.")
            if abs(float(self.score_matrix.sum()) - 1.0) > 1e-3:
                raise ValueError("A matriz de placares precisa somar 1 (aumente o limite de gols).")

    def probability(self, market: str, line: float, selection: str) -> float | None:
        """Probabilidade de a seleção ganhar (sem contar devolução). None se o modelo não cobre o mercado."""
        key = (market, line)
        if key in self.probabilities:
            return self.probabilities[key][selection]
        if self.score_matrix is None:
            return None
        won, _ = outcome_grids(market, line, selection, self.score_matrix.shape[0])
        return float((self.score_matrix * (won == 1.0)).sum())  # ganho inteiro; meio ganho e devolução não contam

    def expected_profit(self, market: str, line: float, selection: str, odd: float) -> float | None:
        """Lucro esperado de 1 unidade à odd dada, segundo o modelo. É o "valor" da aposta."""
        if self.score_matrix is not None:
            won, lost = outcome_grids(market, line, selection, self.score_matrix.shape[0])
            return float((self.score_matrix * (won * (odd - 1.0) - lost)).sum())
        key = (market, line)
        if key not in self.probabilities:
            return None
        return self.probabilities[key][selection] * odd - 1.0

    def one_x_two(self) -> tuple[float, float, float] | None:
        probs = [self.probability("1x2", 0.0, s) for s in ("home", "draw", "away")]
        if any(p is None for p in probs):
            return None
        return (probs[0] or 0.0, probs[1] or 0.0, probs[2] or 0.0)
