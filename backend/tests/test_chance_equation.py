"""Equação de CG do método funil: chutes + escanteios do time, sem os escanteios sequenciais."""

from types import SimpleNamespace

from intellisports.services import alerts, live_insights, pressure


def _snap(minute: int, home_shots: int, home_corners: int, away_shots: int = 0, away_corners: int = 0):
    stats = {
        "home": {"shots": home_shots, "corners": home_corners, "shots_on": 0},
        "away": {"shots": away_shots, "corners": away_corners, "shots_on": 0},
    }
    return SimpleNamespace(minute=minute, stats=stats, status="2H", home_goals=0, away_goals=0)


def test_sequential_corners_do_not_count():
    snaps = [
        _snap(10, 2, 1),  # escanteio aos 10: conta
        _snap(11, 2, 2),  # aos 11, 1 min depois do anterior: sequencial
        _snap(20, 5, 4),  # dois na mesma foto: o 1º conta, o 2º é sequencial
        _snap(30, 9, 5),  # aos 30: conta
    ]
    assert live_insights.chance_equation(snaps, "home") == 9 + 3
    assert live_insights.chance_equation(snaps, "away") == 0
    assert live_insights.chance_equation([], "home") == 0


def test_rule_requires_cg_of_the_team_in_focus():
    snaps = [_snap(m, m // 5, 0, 1, 0) for m in range(1, 80)]  # mandante: 15 chutes aos 79'
    points = pressure.series(pressure.snapshot_points(snaps))
    base = {"minute_from": 75, "minute_to": 88, "pressure_side": "either", "pressure_min": 0, "pressure_minutes": 1}
    ok = alerts.check(alerts.RuleConfig.model_validate({**base, "min_cg_total": 15}), snaps, points)
    assert ok.ok and ok.side == "home"
    assert not alerts.check(alerts.RuleConfig.model_validate({**base, "min_cg_total": 16}), snaps, points).ok


def test_new_field_at_default_keeps_old_hashes():
    from intellisports.services import replay

    old = alerts.RuleConfig.model_validate({"minute_from": 60})
    dump = old.model_dump()
    assert dump["min_cg_total"] == 0
    assert replay.config_hash(old) == replay.config_hash(alerts.RuleConfig.model_validate(dump))
