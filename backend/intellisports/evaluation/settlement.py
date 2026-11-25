"""Liquidação das apostas pelo placar final: quanto cada aposta de 1 unidade ganhou ou perdeu.

Mercados (mesma convenção das odds no banco):
- `1x2`: seleções `home`, `draw`, `away`.
- `ou`: mais/menos `line` gols; seleções `over`, `under`.
- `ah`: handicap asiático; `line` é o handicap do **mandante** (−0,5 = mandante precisa vencer). Seleções `home`,
  `away` (o visitante recebe o handicap oposto).

Linhas de handicap e de gols:
- meia (ex.: −0,5, 2,5): ganha ou perde, nunca empata;
- inteira (ex.: 0, −1, 3): se cair exatamente na linha, a aposta é devolvida (push);
- de quarto (ex.: −0,25, 2,75): a aposta é dividida em duas metades, nas linhas vizinhas (−0,25 = metade em 0 e
  metade em −0,5). Daí os resultados "meio ganho" e "meia perda".
"""

from collections.abc import Iterator
from functools import lru_cache

import numpy as np

MARKETS = ("1x2", "ou", "ah")
SELECTIONS = {"1x2": ("home", "draw", "away"), "ou": ("over", "under"), "ah": ("home", "away")}


class SettlementError(ValueError):
    """Mercado, seleção ou linha que não existem."""


def _split(line: float) -> Iterator[float]:
    """Linhas de quarto viram duas meias apostas nas linhas vizinhas; as outras ficam inteiras."""
    quarters = round(line * 4)
    if abs(line * 4 - quarters) > 1e-9:
        raise SettlementError(f"Linha inválida: {line!r} (precisa ser múltiplo de 0,25).")
    if quarters % 2 != 0:  # ±0,25 e ±0,75
        yield line - 0.25
        yield line + 0.25
    else:
        yield line


def _single(margin: float, odd: float) -> float:
    """Lucro de 1 unidade numa linha simples, dado quanto a seleção ficou acima da linha."""
    if margin > 1e-9:
        return odd - 1.0
    if margin < -1e-9:
        return -1.0
    return 0.0  # push: devolve a aposta


def profit(market: str, line: float, selection: str, odd: float, home_goals: int, away_goals: int) -> float:
    """Lucro (ou prejuízo, negativo) de uma aposta de 1 unidade à odd decimal `odd`."""
    if market not in SELECTIONS or selection not in SELECTIONS[market]:
        raise SettlementError(f"Seleção inválida: {market}/{selection}.")
    if not odd > 1.0:
        raise SettlementError(f"Odd inválida: {odd!r}.")
    if market == "1x2":
        result = "home" if home_goals > away_goals else "away" if away_goals > home_goals else "draw"
        return odd - 1.0 if selection == result else -1.0

    parts = list(_split(line))
    total = 0.0
    for part in parts:
        if market == "ou":
            margin = (home_goals + away_goals) - part
            margin = margin if selection == "over" else -margin
        else:  # ah
            margin = (home_goals - away_goals) + part
            margin = margin if selection == "home" else -margin
        total += _single(margin, odd)
    return total / len(parts)


@lru_cache(maxsize=4096)
def outcome_grids(market: str, line: float, selection: str, size: int) -> tuple[np.ndarray, np.ndarray]:
    """Para cada placar (i gols do mandante, j do visitante) até `size − 1`: fração da aposta ganha e fração perdida.

    O lucro de 1 unidade à odd `o` é ganha × (o − 1) − perdida. Pré-calculado uma vez por mercado/linha/seleção, deixa
    o lucro esperado de uma matriz de placares ser uma soma ponderada, sem liquidar placar por placar.
    """
    won = np.zeros((size, size))
    lost = np.zeros((size, size))
    for i in range(size):
        for j in range(size):
            # À odd 2,00 o lucro de cada metade é +1 (ganha), 0 (devolvida) ou −1 (perdida). Com a odd 3,00, +2/0/−1.
            # As duas equações dão a fração ganha e a perdida: lucro(2) = g − p; lucro(3) = 2g − p.
            at_two = profit(market, line, selection, 2.0, i, j)
            at_three = profit(market, line, selection, 3.0, i, j)
            won[i, j] = at_three - at_two
            lost[i, j] = won[i, j] - at_two
    won.setflags(write=False)
    lost.setflags(write=False)
    return won, lost


def outcome_label(market: str, line: float, selection: str, home_goals: int, away_goals: int) -> str:
    """Resultado da aposta em português: ganhou, meio ganho, devolvida, meia perda ou perdeu."""
    result = profit(market, line, selection, 2.0, home_goals, away_goals)  # odd 2,00: ganho de 1 unidade
    return {1.0: "ganhou", 0.5: "meio ganho", 0.0: "devolvida", -0.5: "meia perda", -1.0: "perdeu"}[round(result, 2)]
