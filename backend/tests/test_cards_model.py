"""Modelo de cartões: sem vazamento (só dias anteriores), encolhimento do árbitro e probabilidades da linha."""

import math
from datetime import date, timedelta

import pytest

from intellisports.forecasting import cards, counts

D0 = date(2020, 1, 1)


def _games(n, referee="Juiz", cards_each=2):
    out = []
    for i in range(n):
        out.append(
            cards.CardGame(
                i, "L", D0 + timedelta(days=i), 1 + i % 10, 11 + i % 10, cards_each, cards_each, 12, 12, referee
            )
        )
    return out


def test_features_use_only_previous_days():
    base = _games(150)
    rows = {r.game.match_id: r for r in cards.build_rows(base)}
    # Mudar um jogo do futuro (e um do mesmo dia) não muda os fatores do jogo 120.
    future = [*base, cards.CardGame(999, "L", base[120].day, 1, 2, 9, 9, 40, 40, "Juiz")]
    future += [
        cards.CardGame(1000 + i, "L", base[-1].day + timedelta(days=1 + i), 1, 11, 9, 9, 40, 40, "Juiz")
        for i in range(5)
    ]
    changed = {r.game.match_id: r for r in cards.build_rows(future)}
    assert changed[120].x == rows[120].x and changed[120].league_mean == rows[120].league_mean
    assert 999 not in rows and min(rows) == counts.MIN_LEAGUE_GAMES  # os 100 primeiros só formam a média da liga


def test_referee_is_shrunk_to_league_mean():
    games = _games(130, referee=None)
    games += [
        cards.CardGame(500 + i, "L", D0 + timedelta(days=130 + i), 1, 11, 4, 4, 12, 12, "Rigoroso") for i in range(3)
    ]
    games.append(cards.CardGame(600, "L", D0 + timedelta(days=140), 2, 12, 2, 2, 12, 12, "Rigoroso"))
    row = next(r for r in cards.build_rows(games) if r.game.match_id == 600)
    # 3 jogos com 8 cartões: encolhido para (24 + 10 × média) / 13, perto da média da liga, longe de 8.
    assert row.referee_games == 3
    shrunk = (24 + 10 * row.league_mean) / 13
    assert row.x["referee"] == pytest.approx(math.log(shrunk / row.league_mean), abs=1e-6) and shrunk < 5.5


def test_over_probabilities():
    assert cards.poisson_over(4.0, 4.5) == pytest.approx(0.3712, abs=1e-4)
    assert cards.negbin_over(4.0, 0.0, 4.5) == pytest.approx(cards.poisson_over(4.0, 4.5))
    assert cards.negbin_over(4.0, 0.2, 8.5) > cards.poisson_over(4.0, 8.5)  # mais variação: cauda longe mais gorda


def test_referee_names_are_unified():
    names = cards.RefereeNames()
    full = names.key("BRASILEIRAO", "Bruno Arleu de Araujo")
    names.add("BRASILEIRAO", full)
    assert names.key("BRASILEIRAO", "Bruno Arleu de Araújo") == full  # acento
    assert names.key("BRASILEIRAO", "Bruno Arleu") == full  # forma curta, um só candidato
    assert names.key("EPL", "Bruno Arleu") != full  # outra liga: sem prova
    names.add("BRASILEIRAO", names.key("BRASILEIRAO", "Bruno Arleu Silva"))
    assert names.key("BRASILEIRAO", "Bruno Arleu") == ("bruno", "arleu")  # dois candidatos: não força


def test_cup_game_uses_the_teams_domestic_leagues():
    """Copa sem histórico próprio: a média é a das ligas nacionais dos dois times (só jogos anteriores)."""
    games = [
        cards.CardGame(i, "L1", D0 + timedelta(days=i), 1 + i % 10, 11 + i % 10, 2, 2, 12, 12, None) for i in range(120)
    ]
    games += [
        cards.CardGame(500 + i, "L2", D0 + timedelta(days=i), 21 + i % 10, 31 + i % 10, 3, 3, 12, 12, None)
        for i in range(120)
    ]
    cup = cards.CardGame(900, "UEL", D0 + timedelta(days=200), 1, 21, -1, -1, None, None, None)
    row = next(r for r in cards.build_rows([*games, cup]) if r.game.match_id == 900)
    assert row.league_from == ("L1", "L2") and row.league_mean == pytest.approx((4 + 6) / 2)
    unknown = cards.CardGame(901, "UEL", D0 + timedelta(days=200), 777, 888, -1, -1, None, None, None)
    assert all(r.game.match_id != 901 for r in cards.build_rows([*games, unknown]))  # times sem liga: fica de fora
