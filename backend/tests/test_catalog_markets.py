"""Mercados do catálogo: escadas de linhas, preço "limite" (total do momento + 0,5), linha asiática total + 1,
corrida aos N escanteios e liquidação do 1º tempo pela foto do intervalo."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from intellisports.services import alerts, live_feed

T0 = datetime(2026, 11, 26, 20, 0, tzinfo=UTC)


def snap(minute, hg=0, ag=0, hc=0, ac=0, status="2H"):
    return SimpleNamespace(
        minute=minute,
        status=status,
        home_goals=hg,
        away_goals=ag,
        captured_at=T0 + timedelta(minutes=minute),
        stats={"home": {"corners": hc}, "away": {"corners": ac}},
    )


ODDS = SimpleNamespace(
    markets={
        "goals_ladder": {"1.5": {"over": 1.9, "under": 1.8}},
        "goals_ht_ladder": {"0.5": {"over": 1.7, "under": 2.05}, "1.5": {"over": 3.5, "under": 1.25}},
        "corners_ladder": {"7": {"over": 1.5, "exactly": 3.4, "under": 7.0}},
        "corners_ht_ladder": {"4": {"over": 1.8, "exactly": 2.9, "under": 4.0}},
        "corners": {"line": 8.0, "over": 1.95, "under": 1.85},
        "corner_race": {"5": {"home": 2.0, "away": 4.0, "neither": 2.5}},
    }
)


def test_parse_ladders_keep_only_complete_lines():
    item = {
        "fixture": {"id": 1, "status": {"elapsed": 72}},
        "teams": {"home": {"goals": 1}, "away": {"goals": 0}},
        "status": {},
        "odds": [
            {
                "name": "Match Corners",
                "values": [
                    {"value": "Over", "odd": "1.5", "handicap": "7"},
                    {"value": "Exactly", "odd": "3.4", "handicap": "7"},
                    {"value": "Under", "odd": "7", "handicap": "7"},
                    {"value": "Over", "odd": "5", "handicap": "9", "suspended": True},
                    {"value": "Under", "odd": "1.5", "handicap": "9"},
                ],
            },
            {
                "name": "Over/Under (1st Half)",
                "values": [
                    {"value": "Over", "odd": "2.1", "handicap": "1.5"},
                    {"value": "Under", "odd": "1.666", "handicap": "1.5"},
                ],
            },
        ],
    }
    markets = live_feed.parse_live_odds(item, 1, T0).markets
    assert markets["corners_ladder"] == {"7": {"over": 1.5, "exactly": 3.4, "under": 7.0}}  # a linha 9 suspensa sai
    assert markets["goals_ht_ladder"] == {"1.5": {"over": 2.1, "under": 1.666}}


def test_limit_prices_use_the_line_of_the_moment():
    now = snap(72, hg=1, hc=4, ac=3)  # 1 gol e 7 escanteios
    line, odd, fair = alerts.market_at(ODDS, "goals_limit_ft", "home", now)
    assert line == 1.5 and odd == 1.9 and 0.48 < fair < 0.5
    line, odd, fair = alerts.market_at(ODDS, "corners_limit_ft", None, now)
    assert line == 7 and odd == 1.5 and fair == pytest.approx((1 / 1.5) / (1 / 1.5 + 1 / 3.4 + 1 / 7.0))
    assert alerts.market_at(ODDS, "corners_asian_next", None, now)[0] == 8.0  # linha = total + 1
    assert alerts.market_at(ODDS, "corners_asian_next", None, snap(72, hc=4, ac=4))[1] is None  # linha não bate
    assert alerts.market_at(ODDS, "corner_race", "away", now, race_n=5)[1] == 4.0
    assert alerts.market_at(ODDS, "goals_limit_ht", "home", snap(38, hg=1, status="1H"))[0] == 1.5


def test_halftime_and_race_helpers():
    first = [snap(40, hg=0, status="1H"), snap(45, hg=1, status="HT"), snap(50, hg=1)]
    assert alerts.halftime_snapshot(first).home_goals == 1
    assert alerts.halftime_snapshot([snap(30, status="1H")]) is None  # 1º tempo ainda rolando
    no_ht_photo = [snap(44, hg=0, status="1H"), snap(47, hg=1, status="2H")]
    assert alerts.halftime_snapshot(no_ht_photo).home_goals == 0  # sem foto do intervalo: a última do 1º tempo
    race = [snap(20, hc=3, ac=4), snap(25, hc=4, ac=5), snap(30, hc=5, ac=5)]
    assert alerts.race_winner(race, 5) == "away"
    assert alerts.race_winner([snap(20, hc=4, ac=4), snap(25, hc=5, ac=5)], 5) == "both"
    assert alerts.race_winner(race, 9) is None


def test_ht_markets_only_fire_in_the_first_half():
    config = alerts.RuleConfig.model_validate(
        {"minute_from": 30, "minute_to": 40, "pressure_side": "none", "target": "goals_limit_ht"}
    )
    assert alerts.check(config, [snap(35, status="1H")], []).ok
    assert not alerts.check(config, [snap(35, status="HT")], []).ok
    with pytest.raises(ValueError):
        alerts.RuleConfig.model_validate({"minute_from": 50, "minute_to": 60, "target": "corners_limit_ht"})


def test_no_focus_side_still_checks_recent_counts_of_both_teams():
    # Regra 26 (05/12/2026): sem time em foco, "2 escanteios em 10 min" soma os dois times; antes era ignorado.
    config = alerts.RuleConfig.model_validate(
        {"minute_from": 20, "minute_to": 40, "pressure_side": "none", "min_corners_10": 2, "target": "corners_limit_ht"}
    )
    quiet = [snap(20, hc=1, status="1H"), snap(33, hc=1, status="1H")]
    assert not alerts.check(config, quiet, []).ok
    one_each = [snap(20, hc=1, status="1H"), snap(33, hc=2, ac=1, status="1H")]
    assert alerts.check(config, one_each, []).ok


def test_corner_ladder_over_loses_on_exactly():
    # "Over N" da escada de 3 vias: exatamente N é outro resultado da casa, não devolução.
    assert alerts._ladder_over_profit(5.0, 2.6, 6) == pytest.approx(1.6)
    assert alerts._ladder_over_profit(5.0, 2.6, 5) == -1.0


def test_catalog_rules_are_valid_once_per_match_and_short_windows():
    for item in alerts.CATALOG_RULES:
        config = alerts.RuleConfig.model_validate(item["config"])
        assert config.cooldown_minutes >= 90  # uma entrada por jogo
        assert config.minute_to - config.minute_from <= 25  # janela curta, como nos produtos de referência
        assert "não testada" in str(item["hypothesis"])
