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
    no_ht_photo = [snap(45, hg=0, status="1H"), snap(47, hg=1, status="2H")]
    assert alerts.halftime_snapshot(no_ht_photo).home_goals == 0  # sem foto do intervalo: a última do 1º tempo
    stopped = [snap(39, hg=0, status="1H"), snap(90, hg=2, status="FT")]
    assert alerts.halftime_snapshot(stopped) is None  # a coleta parou aos 39': o intervalo não é conhecido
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


def test_asian_corners_of_the_first_half_use_total_plus_one():
    odds = SimpleNamespace(markets={"corners_ht": {"line": 5.0, "over": 1.9, "under": 1.9}})
    line, odd, fair = alerts.market_at(odds, "corners_asian_ht", None, snap(38, hc=3, ac=1, status="1H"))
    assert line == 5.0 and odd == 1.9 and fair == pytest.approx(0.5)
    assert alerts.market_at(odds, "corners_asian_ht", None, snap(38, hc=3, ac=2, status="1H"))[1] is None
    with pytest.raises(ValueError):
        alerts.RuleConfig.model_validate({"minute_from": 50, "minute_to": 60, "target": "corners_asian_ht"})


def test_asian_corners_on_the_main_line_of_the_house():
    # Hack Canto Asiático (19/12/2026): a linha principal da casa, qualquer que seja, desde que acima do total.
    odds = SimpleNamespace(
        markets={
            "corners": {"line": 9.5, "over": 2.0, "under": 1.8},
            "corners_ht": {"line": 5.0, "over": 1.9, "under": 1.9},
        }
    )
    line, odd, fair = alerts.market_at(odds, "corners_asian_main", None, snap(82, hc=5, ac=3))
    assert line == 9.5 and odd == 2.0 and fair == pytest.approx((1 / 2.0) / (1 / 2.0 + 1 / 1.8))
    assert alerts.market_at(odds, "corners_asian_main", None, snap(82, hc=6, ac=4))[1] is None  # linha abaixo do total
    assert alerts.market_at(odds, "corners_asian_main_ht", None, snap(38, hc=2, ac=1, status="1H"))[0] == 5.0
    with pytest.raises(ValueError):
        alerts.RuleConfig.model_validate({"minute_from": 50, "minute_to": 60, "target": "corners_asian_main_ht"})


def test_asian_corners_wait_for_limit_or_next_line_from_the_house_total():
    # Heidenheim × Braunschweig (20/12/2026): 7 escanteios e linha 8,5 pede 2 a mais. Com max_line_ahead = 1, só entra
    # em 7,5 (limite) ou 8,0 (asiático); o total vem da escada de 3 vias da casa quando ela existe.
    def odds_with(line: float, ladder: dict[str, dict[str, float]] | None = None) -> SimpleNamespace:
        markets: dict[str, object] = {"corners_ht": {"line": line, "over": 1.95, "under": 1.85}}
        if ladder is not None:
            markets["corners_ht_ladder"] = ladder
        return SimpleNamespace(markets=markets)

    now = snap(36, hc=6, ac=1, status="1H")
    assert alerts.market_at(odds_with(8.5), "corners_asian_main_ht", "home", now, max_line_ahead=1)[1] is None
    assert alerts.market_at(odds_with(8.5), "corners_asian_main_ht", "home", now)[0] == 8.5  # sem o campo: como antes
    assert alerts.market_at(odds_with(7.5), "corners_asian_main_ht", "home", now, max_line_ahead=1)[0] == 7.5
    assert alerts.market_at(odds_with(8.0), "corners_asian_main_ht", "home", now, max_line_ahead=1)[0] == 8.0
    # A casa já conta 8 (escada começa em 9): 8,5 é o limite dela, mesmo com a nossa foto em 7.
    ahead = odds_with(8.5, {"9": {"over": 4.0, "exactly": 2.5, "under": 2.0}})
    assert alerts.market_at(ahead, "corners_asian_main_ht", "home", now, max_line_ahead=1)[0] == 8.5
    assert alerts.house_corner_total(None, 7) == 7


def test_score_scenarios_level_favorite_behind_and_leader_down():
    red = SimpleNamespace(side="home", type="Card", detail="Red Card")
    assert alerts._scenario("level", 1, 1, None, [])
    assert alerts._scenario("favorite_behind_by_1", 0, 1, "home", [])
    assert not alerts._scenario("favorite_behind_by_1", 0, 1, "away", [])  # o favorito está ganhando
    assert not alerts._scenario("favorite_behind_by_1", 0, 2, "home", [])  # diferença de 2
    assert alerts._scenario("leader_down_by_1", 1, 0, None, [red])  # o mandante ganha com um a menos
    assert not alerts._scenario("leader_down_by_1", 0, 1, None, [red])  # expulsão no time que perde
    config = alerts.RuleConfig.model_validate(
        {
            "minute_from": 65,
            "minute_to": 70,
            "pressure_side": "none",
            "target": "goals_limit_ft",
            "scenarios": ["level", "favorite_behind_by_1"],
        }  # fmt: skip
    )
    assert alerts.check(config, [snap(66, hg=0, ag=1)], [], [], favorite="home").ok
    assert not alerts.check(config, [snap(66, hg=0, ag=1)], [], [], favorite="away").ok


def test_new_fields_at_default_keep_the_old_config_hash():
    from intellisports.services import replay

    base = alerts.RuleConfig.model_validate({"minute_from": 20, "minute_to": 40})
    dump = base.model_dump()
    for key in replay.ADDED_2026_12_06:
        dump.pop(key)
    import hashlib
    import json

    assert replay.config_hash(base) == hashlib.sha256(json.dumps(dump, sort_keys=True).encode()).hexdigest()
    assert replay.config_hash(base.model_copy(update={"min_shots_on_total": 4})) != replay.config_hash(base)


def test_catalog_rules_are_valid_once_per_match_and_short_windows():
    for item in alerts.CATALOG_RULES:
        config = alerts.RuleConfig.model_validate(item["config"])
        assert config.cooldown_minutes >= 90  # uma entrada por jogo
        assert config.minute_to - config.minute_from <= 25  # janela curta, como nos produtos de referência
        assert "não testada" in str(item["hypothesis"])


def _danger_snap(minute, home):
    return SimpleNamespace(
        minute=minute,
        status="1H",
        home_goals=0,
        away_goals=0,
        captured_at=T0 + timedelta(minutes=minute),
        stats={"home": home, "away": {"shots_in_box": 0, "shots_on": 0, "corners": 0}},
    )


def test_own_appm_counts_danger_per_minute_in_game_and_last_ten():
    from intellisports.services import live_insights, pressure

    snaps = [
        _danger_snap(20, {"shots_in_box": 2, "shots_on": 1, "corners": 1}),
        _danger_snap(30, {"shots_in_box": 4, "shots_on": 3, "corners": 3}),
    ]
    assert live_insights.danger(snaps[-1], "home") == 10  # 10 lances em 30 min: APPM 0,33; nos últimos 10: 0,6
    points = [pressure.PressurePoint(minute=30, home=10.0, away=0.0)]
    base = {"minute_from": 25, "minute_to": 35, "pressure_side": "home", "pressure_min": 0, "pressure_minutes": 1}
    assert alerts.check(alerts.RuleConfig.model_validate({**base, "min_appm_total": 0.33}), snaps, points).ok
    assert not alerts.check(alerts.RuleConfig.model_validate({**base, "min_appm_total": 0.34}), snaps, points).ok
    assert alerts.check(alerts.RuleConfig.model_validate({**base, "min_appm_10": 0.6}), snaps, points).ok
    assert not alerts.check(alerts.RuleConfig.model_validate({**base, "min_appm_10": 0.61}), snaps, points).ok
    no_box = [SimpleNamespace(**{**vars(s), "stats": {"home": {"shots_on": 9}, "away": {}}}) for s in snaps]
    assert not alerts.check(alerts.RuleConfig.model_validate({**base, "min_appm_10": 0.1}), no_box, points).ok
