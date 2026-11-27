"""Escanteios por time: duas linhas por jogo, sem vazamento, força relativa com o sinal de cada lado."""

import math
from datetime import date, timedelta

import pytest

from intellisports.forecasting import team_counts as tc
from intellisports.forecasting.counts import CountGame

D0 = date(2020, 1, 1)


def _games(n=130):
    return [CountGame(i, "L", D0 + timedelta(days=i), 1 + i % 10, 11 + i % 10, 6, 4, 14, 10, None) for i in range(n)]


def test_two_rows_per_game_and_no_future():
    base = _games()
    rows = tc.build_rows(base, {})
    by = {(r.game.match_id, r.side): r for r in rows}
    assert (120, "home") in by and (120, "away") in by
    assert by[(120, "home")].league_mean == pytest.approx(6.0) and by[(120, "away")].league_mean == pytest.approx(4.0)
    future = [*base, CountGame(999, "L", base[120].day, 1, 11, 20, 0, 40, 0, None)]  # mesmo dia: não entra
    changed = {(r.game.match_id, r.side): r for r in tc.build_rows(future, {})}
    assert changed[(120, "home")].x == by[(120, "home")].x


def test_market_strength_has_each_side_sign():
    feats = tc.market_features({"home": 1.5, "draw": 4.0, "away": 7.0}, {"over": 1.8, "under": 2.0})
    assert feats.sup > 0 and feats.open > 0
    rows = tc.build_rows(_games(), {120: feats})
    by = {(r.game.match_id, r.side): r for r in rows}
    assert by[(120, "home")].x["sup"] == pytest.approx(feats.sup)
    assert by[(120, "away")].x["sup"] == pytest.approx(-feats.sup)  # favorito de um lado é azarão do outro
    assert by[(120, "home")].x["open"] == by[(120, "away")].x["open"]
    inv = {"home": 1 / 1.5, "away": 1 / 7.0}
    assert feats.sup == pytest.approx(math.log(inv["home"] / inv["away"]))
    assert tc.market_features(None, None) == tc.MarketFeatures()
