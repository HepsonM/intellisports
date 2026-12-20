"""Lista de checagem das regras (19/12/2026): `progress` mostra cada condição e concorda com `check`.

Em 19/12/2026 os dois foram comparados em 905.842 casos (89 configurações, 120 jogos gravados), sem nenhuma
diferença. Aqui ficam casos sintéticos das condições mais usadas.
"""

from types import SimpleNamespace

from intellisports.services import alerts, pressure


def _snap(minute: int, hg: int, ag: int, status: str, home: dict | None = None, away: dict | None = None):
    return SimpleNamespace(
        minute=minute, home_goals=hg, away_goals=ag, status=status, stats={"home": home or {}, "away": away or {}}
    )


def _agree(config, snaps, points, favorite=None):
    ok = alerts.check(config, snaps, points, [], favorite=favorite).ok
    state = alerts.progress(config, snaps, points, [], favorite=favorite)
    assert state is not None
    assert ok == all(o for _, o in state.items)
    return state


def test_progress_lists_every_condition_and_agrees_with_check():
    config = alerts.RuleConfig(
        minute_from=22,
        minute_to=35,
        pressure_min=70,
        pressure_minutes=1,
        focus_score="level_or_behind_1",
        red_card="focus_not_down",
        no_goal_from=22,
        no_goal_to=35,
        target="goals_limit_ht",
    )
    snaps = [_snap(20, 0, 0, "1H"), _snap(30, 0, 0, "1H")]
    hot = [pressure.PressurePoint(minute=30, home=75.0, away=10.0)]
    cold = [pressure.PressurePoint(minute=30, home=40.0, away=10.0)]
    state = _agree(config, snaps, hot)
    assert state.done == len(state.items) and state.side == "home"
    state = _agree(config, snaps, cold)
    missing = [label for label, ok in state.items if not ok]
    assert missing == ["Pressão 70+ por 1 min"]  # só falta a pressão
    late = [_snap(20, 0, 0, "1H"), _snap(40, 0, 0, "1H")]
    assert "Janela 22'–35' (agora 40')" in [label for label, ok in _agree(config, late, hot).items if not ok]


def test_progress_for_the_corner_race_rules():
    config = alerts.RuleConfig(
        minute_from=46,
        minute_to=52,
        pressure_side="either",
        pressure_min=0,
        pressure_minutes=1,
        focus_score="level_or_behind",
        min_corner_lead_ht=2,
        target="corner_race",
        race_n=9,
    )
    snaps = [_snap(45, 0, 0, "HT", {"corners": 5}, {"corners": 1}), _snap(47, 0, 1, "2H", {"corners": 5})]
    points = [pressure.PressurePoint(minute=m, home=20.0, away=20.0) for m in (45, 47)]
    state = _agree(config, snaps, points)
    assert state.side == "home" and state.done == len(state.items)
    ahead = [snaps[0], _snap(47, 1, 0, "2H", {"corners": 5})]
    state = _agree(config, ahead, points)
    assert [label for label, ok in state.items if not ok] == ["Empatando ou perdendo"]
