"""Liquidação: parte crítica (regra 9). Casos de referência do handicap asiático conferidos à mão."""

import pytest

from intellisports.evaluation.settlement import SettlementError, outcome_label, profit


@pytest.mark.parametrize(
    ("selection", "score", "expected"),
    [("home", (2, 1), 1.5), ("draw", (2, 1), -1.0), ("away", (0, 3), 1.5), ("draw", (1, 1), 1.5)],
)
def test_1x2(selection, score, expected):
    assert profit("1x2", 0.0, selection, 2.5, *score) == pytest.approx(expected)


@pytest.mark.parametrize(
    ("line", "selection", "score", "expected"),
    [
        (2.5, "over", (2, 1), 0.9),
        (2.5, "under", (2, 1), -1.0),
        (2.5, "under", (1, 1), 0.9),
        (3.0, "over", (2, 1), 0.0),  # exatamente 3 gols: devolvida
        (2.75, "over", (2, 1), 0.45),  # metade em 2,5 (ganha) e metade em 3,0 (devolvida)
        (2.75, "under", (2, 1), -0.5),  # meia perda
        (2.25, "over", (1, 1), -0.5),  # metade em 2,0 (devolvida) e metade em 2,5 (perde)
        (2.25, "under", (1, 1), 0.45),
    ],
)
def test_over_under(line, selection, score, expected):
    assert profit("ou", line, selection, 1.9, *score) == pytest.approx(expected)


@pytest.mark.parametrize(
    ("line", "selection", "score", "expected", "label"),
    [
        # Handicap do mandante −0,5: precisa vencer.
        (-0.5, "home", (1, 0), 1.0, "ganhou"),
        (-0.5, "home", (1, 1), -1.0, "perdeu"),
        (-0.5, "away", (1, 1), 1.0, "ganhou"),
        # 0 (empate anula): no empate, devolvida.
        (0.0, "home", (1, 1), 0.0, "devolvida"),
        (0.0, "away", (0, 2), 1.0, "ganhou"),
        # −0,25: metade em 0 e metade em −0,5. Empate = meia perda para o mandante, meio ganho para o visitante.
        (-0.25, "home", (1, 1), -0.5, "meia perda"),
        (-0.25, "away", (1, 1), 0.5, "meio ganho"),
        (-0.25, "home", (2, 1), 1.0, "ganhou"),
        # −0,75: metade em −0,5 e metade em −1. Vitória por 1 = meio ganho.
        (-0.75, "home", (2, 1), 0.5, "meio ganho"),
        (-0.75, "away", (2, 1), -0.5, "meia perda"),
        (-0.75, "home", (3, 1), 1.0, "ganhou"),
        # −1: vitória por 1 = devolvida.
        (-1.0, "home", (2, 1), 0.0, "devolvida"),
        # +1,25 para o mandante (visitante favorito): derrota por 1 = metade em +1 (devolvida) e metade em +1,5
        # (ganha) para o mandante.
        (1.25, "home", (0, 1), 0.5, "meio ganho"),
        (1.25, "away", (0, 1), -0.5, "meia perda"),
    ],
)
def test_asian_handicap(line, selection, score, expected, label):
    assert profit("ah", line, selection, 2.0, *score) == pytest.approx(expected)
    assert outcome_label("ah", line, selection, *score) == label


def test_half_win_pays_half_of_the_profit():
    assert profit("ah", -0.75, "home", 1.95, 2, 1) == pytest.approx(0.475)


def test_both_sides_of_a_fair_line_mirror_each_other():
    """Com odd 2,00 dos dois lados, o lucro de um lado é sempre o prejuízo do outro."""
    for line in (-1.75, -1.25, -0.75, -0.25, 0.0, 0.25, 0.5, 1.0):
        for score in ((0, 0), (1, 0), (2, 0), (0, 1), (3, 1), (1, 2)):
            assert profit("ah", line, "home", 2.0, *score) == pytest.approx(-profit("ah", line, "away", 2.0, *score))


@pytest.mark.parametrize(
    ("market", "line", "selection", "odd"),
    [("1x2", 0, "over", 2.0), ("ah", 0.1, "home", 2.0), ("ou", 2.5, "over", 1.0), ("btts", 0, "yes", 2.0)],
)
def test_invalid(market, line, selection, odd):
    with pytest.raises(SettlementError):
        profit(market, line, selection, odd, 1, 0)
