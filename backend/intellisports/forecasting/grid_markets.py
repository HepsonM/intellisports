"""Mercados de dois lados a partir de duas contagens: handicap asiático e 1x2 (escanteios, cartões, gols).

Os modelos por time dão a distribuição de cada lado (binomial negativa: λ e α). A matriz "mandante i × visitante j"
supõe as duas contagens independentes dado o modelo (conferido em `scripts/evaluate_corners_handicap.py`). Dela sai
qualquer linha, inclusive as de quarto e as inteiras com devolução, pela mesma liquidação do Avaliador
(`settlement.outcome_grids`).

Chance "efetiva" de um lado com devolução possível: ganha / (ganha + perde), a que torna a odd justa 1/p. É a mesma
escala da chance da casa sem margem, então a diferença entre as duas é comparável à das linhas de mais/menos.
"""

import math

import numpy as np

from intellisports.evaluation.settlement import outcome_grids

SIZE = 31  # 0 a 30 eventos por lado: escanteios e cartões quase nunca passam disso (o resto da cauda é normalizado)


def pmf(lam: float, alpha: float, size: int = SIZE) -> np.ndarray:
    """P(0..size−1) de uma binomial negativa (variância = λ + α·λ²); Poisson com α = 0."""
    out = np.zeros(size)
    if alpha <= 1e-9:
        term = math.exp(-lam)
        for k in range(size):
            out[k] = term
            term *= lam / (k + 1)
        return out
    r = 1.0 / alpha
    p = r / (r + lam)
    term = p**r
    for k in range(size):
        out[k] = term
        term *= (k + r) / (k + 1) * (1 - p)
    return out


_NODES, _WEIGHTS = np.polynomial.hermite_e.hermegauss(9)  # quadratura de uma normal padrão
_WEIGHTS = _WEIGHTS / _WEIGHTS.sum()


def matrix(
    lam_home: float, alpha_home: float, lam_away: float, alpha_away: float, sigma: float = 0.0, size: int = SIZE
) -> np.ndarray:
    """P(mandante i, visitante j). Com `sigma` > 0, um fator de domínio ε ~ Normal(0, σ²) sobe um lado e desce o
    outro (médias λ·e^ε e λ·e^−ε): as contagens dos dois times andam em sentidos opostos (correlação negativa), como
    nos escanteios, e a diferença fica mais espalhada que a de duas contagens independentes. Com `sigma` < 0, o fator
    sobe os dois lados juntos (correlação positiva) e sai do α de cada lado, que mantém a própria variância."""
    if sigma == 0:
        grid: np.ndarray = np.outer(pmf(lam_home, alpha_home, size), pmf(lam_away, alpha_away, size))
        return np.asarray(grid / float(grid.sum()))
    grid = np.zeros((size, size))
    s = abs(sigma)
    shrink = math.exp(-(s**2) / 2)  # mantém a média de cada lado: E[e^ε] = e^(σ²/2)
    opposite = -1.0 if sigma > 0 else 1.0
    if sigma < 0:
        # Fator comum (árbitro rigoroso, jogo quente): parte da variação extra de cada lado passa a ser compartilhada,
        # e a variância de cada lado fica a mesma (λ²·(e^σ² − 1) sai do α próprio). A diferença fica mais concentrada.
        common = math.exp(s**2) - 1
        alpha_home, alpha_away = max(alpha_home - common, 0.0), max(alpha_away - common, 0.0)
    for node, weight in zip(_NODES, _WEIGHTS, strict=True):
        home = lam_home * math.exp(s * node) * shrink
        away = lam_away * math.exp(opposite * s * node) * shrink
        grid += weight * np.outer(pmf(home, alpha_home, size), pmf(away, alpha_away, size))
    return np.asarray(grid / float(grid.sum()))


def won_lost(grid: np.ndarray, market: str, line: float, side: str) -> tuple[float, float]:
    """Fração esperada da aposta ganha e perdida (meio ganho e devolução contam pela metade ou zero)."""
    won, lost = outcome_grids(market, line, side, grid.shape[0])
    return float((grid * won).sum()), float((grid * lost).sum())


def ah_effective(grid: np.ndarray, line: float, side: str) -> float:
    """Chance efetiva do lado no handicap asiático (linha do ponto de vista do mandante)."""
    won, lost = won_lost(grid, "ah", line, side)
    return won / (won + lost) if won + lost > 0 else 0.5


def three_way(grid: np.ndarray) -> tuple[float, float, float]:
    """P(mandante tem mais), P(igual), P(visitante tem mais)."""
    home = float(np.tril(grid, -1).sum())
    draw = float(np.trace(grid))
    return home, draw, max(0.0, 1.0 - home - draw)
