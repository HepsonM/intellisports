"""Leituras do jogo ao vivo: lances por minuto e quem chutou, posse recente, picos, períodos, selos e jogadores."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from intellisports.services import api_football, live_insights, pressure

T0 = datetime(2026, 11, 25, 20, 0, tzinfo=UTC)


def snap(minute, home=None, away=None, players=None):
    stats = {"home": home or {}, "away": away or {}}
    if players is not None:
        stats["players"] = players
    return SimpleNamespace(minute=minute, captured_at=T0 + timedelta(minutes=minute), stats=stats)


def test_actions_by_minute_with_shooters_carried_between_photos():
    snaps = [
        snap(1, {"shots": 0, "shots_on": 0, "corners": 0}, players={"9": {"side": "home", "name": "Alvarez"}}),
        snap(
            2,
            {"shots": 2, "shots_on": 1, "corners": 1},
            players={
                "9": {"side": "home", "name": "Alvarez", "sh": 1, "sho": 1},
                "7": {"side": "home", "name": "Griezmann", "sh": 1},
            },
        ),
        snap(3, {"shots": 2, "shots_on": 1, "corners": 1}),  # sem bloco de jogadores: nada mudou
        snap(
            4,
            {"shots": 3, "shots_on": 1, "corners": 1},
            players={
                "9": {"side": "home", "name": "Alvarez", "sh": 2, "sho": 1},
                "7": {"side": "home", "name": "Griezmann", "sh": 1},
            },
        ),
    ]
    got = [(a.minute, a.kind, a.count, a.who) for a in live_insights.actions(snaps)]
    assert got == [
        (2, "shot_on", 1, ("Alvarez",)),
        (2, "shot_off", 1, ("Griezmann",)),
        (2, "corner", 1, ()),
        (4, "shot_off", 1, ("Alvarez",)),
    ]


def test_recent_possession_is_only_the_interval():
    # 50% até o minuto 10; no minuto 20 a posse acumulada é 60%: nos 10 minutos do meio, o mandante teve 70%.
    snaps = [snap(10, {"possession": 50}, {"possession": 50}), snap(20, {"possession": 60}, {"possession": 40})]
    assert live_insights.recent_possession(snaps) == [(20, 70.0)]


def test_windows_count_only_what_happened_inside():
    snaps = [
        snap(30, {"xg": 0.5, "shots": 4, "possession": 55}, {"xg": 0.1, "shots": 1, "possession": 45}),
        snap(45, {"xg": 0.6, "shots": 5, "possession": 50}, {"xg": 0.9, "shots": 4, "possession": 50}),
        snap(60, {"xg": 1.6, "shots": 9, "possession": 52}, {"xg": 1.0, "shots": 5, "possession": 48}),
    ]
    series = [pressure.PressurePoint(m, 40.0 if m > 45 else 10.0, 10.0) for m in range(1, 61)]
    by_key = {w["key"]: w for w in live_insights.windows(snaps, series)}
    assert set(by_key) == {"all", "1H", "2H", "last15"}
    assert by_key["2H"]["stats"]["xg"] == [1.0, 0.1] and by_key["2H"]["stats"]["shots"] == [4.0, 1.0]
    assert by_key["2H"]["possession_home"] == 58.0  # (52·60 − 50·45) / 15
    assert by_key["2H"]["dominance"] == 0.8 and by_key["1H"]["dominance"] == 0.5


def test_peaks_strong_pressure_and_superiority():
    calm = [pressure.PressurePoint(m, 10.0, 8.0) for m in range(1, 31)]
    burst = [pressure.PressurePoint(m, 70.0, 5.0) for m in range(31, 39)]
    series = calm + burst
    assert {side for _, side in live_insights.peaks(series)} == {"home"}
    assert live_insights.strong_pressure(series) == "home"
    assert live_insights.strong_pressure(calm) is None
    assert live_insights.superiority(calm) is None
    assert live_insights.superiority([pressure.PressurePoint(m, 30.0, 5.0) for m in range(1, 31)]) == "home"


def test_parse_players_and_lineup_grid():
    item = {
        "fixture": {"id": 1, "timestamp": int(T0.timestamp()), "status": {"short": "2H", "elapsed": 60}},
        "league": {"id": 2, "season": 2026},
        "teams": {"home": {"id": 10, "name": "A"}, "away": {"id": 20, "name": "B"}},
        "goals": {"home": 1, "away": 0},
        "players": [
            {
                "team": {"id": 10},
                "players": [
                    {
                        "player": {"id": 9, "name": "Alvarez"},
                        "statistics": [
                            {
                                "games": {"minutes": 60, "number": 19, "position": "F", "rating": "7.4"},
                                "shots": {"total": 3, "on": 2},
                                "goals": {"total": 1, "assists": 0},
                                "fouls": {"drawn": 2, "committed": 1},
                                "tackles": {"total": 1},
                                "cards": {"yellow": 1, "red": 0},
                            }
                        ],
                    }
                ],
            }
        ],
        "lineups": [
            {
                "team": {"id": 10},
                "formation": "4-4-2",
                "startXI": [{"player": {"id": 9, "name": "Alvarez", "number": 19, "pos": "F", "grid": "4:1"}}],
            }
        ],
    }
    state = api_football.parse_fixture(item)
    alvarez = state.stats["players"]["9"]
    assert alvarez["sh"] == 3 and alvarez["sho"] == 2 and alvarez["g"] == 1 and alvarez["fc"] == 1
    assert alvarez["fd"] == 2 and alvarez["tk"] == 1 and alvarez["yc"] == 1 and alvarez["rating"] == 7.4
    assert alvarez["grid"] == "4:1" and alvarez["xi"] is True
    assert "rc" not in alvarez and "a" not in alvarez  # zeros ficam de fora
    assert state.stats["formation"] == {"home": "4-4-2"}


def test_big_chance_is_an_xg_jump_without_goal_between_close_snapshots() -> None:
    def s(minute: int, xg_home: float, home_goals: int = 0) -> SimpleNamespace:
        return SimpleNamespace(
            minute=minute,
            home_goals=home_goals,
            away_goals=0,
            stats={"home": {"xg": xg_home}, "away": {"xg": 0.1}},
        )

    snaps = [s(10, 0.2), s(11, 0.6), s(12, 1.3, home_goals=1), s(20, 1.8), s(21, 1.85)]
    # 10'→11': +0,40 sem gol = chance clara; 11'→12': gol (já tem aviso); 12'→20': buraco na coleta
    assert live_insights.big_chances(snaps) == [(11, "home", 0.4)]
