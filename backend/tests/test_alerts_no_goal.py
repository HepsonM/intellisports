"""Aborto do funil combado: gol numa faixa de minutos cancela a entrada (pedido do usuário, 17/12/2026)."""

from types import SimpleNamespace

from intellisports.services import alerts, pressure, replay


def _snap(minute: int, hg: int, ag: int, status: str = "1H") -> SimpleNamespace:
    return SimpleNamespace(minute=minute, home_goals=hg, away_goals=ag, status=status, stats={})


def test_goal_between_counts_only_goals_inside_the_range():
    early_goal = [_snap(10, 1, 0), _snap(21, 1, 0), _snap(30, 1, 0), _snap(36, 1, 0)]
    assert not alerts.goal_between(early_goal, 22, 35)  # o gol foi antes dos 22'
    inside = [_snap(21, 0, 0), _snap(25, 0, 1), _snap(36, 0, 1)]
    assert alerts.goal_between(inside, 22, 35)
    after = [_snap(21, 0, 0), _snap(35, 0, 0), _snap(37, 1, 0)]
    assert not alerts.goal_between(after, 22, 35)  # o gol foi depois da faixa
    assert not alerts.goal_between([_snap(20, 0, 0)], 22, 35)  # a faixa ainda não começou
    assert alerts.goal_between([_snap(23, 1, 0)], 22, 35)  # sem foto antes: parte de 0 × 0


def test_rule_with_abort_range_does_not_fire_after_a_goal_in_it():
    config = alerts.RuleConfig(
        minute_from=36, minute_to=39, pressure_side="none", target="corners_limit_ht", no_goal_from=22, no_goal_to=35
    )
    quiet = [_snap(20, 0, 0), _snap(30, 0, 0), _snap(36, 0, 0)]
    assert alerts.check(config, quiet, []).ok
    scored = [_snap(20, 0, 0), _snap(30, 1, 0), _snap(36, 1, 0)]
    result = alerts.check(config, scored, [])
    assert not result.ok and result.reason == "saiu gol na faixa de aborto"


def test_appm_v2_counts_all_shots_plus_shots_on_per_minute():
    snap = SimpleNamespace(minute=40, stats={"home": {"shots": 10, "shots_on": 6}, "away": {}})
    assert alerts.shot_rate(snap, "home") == 0.4
    assert alerts.shot_rate(snap, "away") == 0.0
    config = alerts.RuleConfig(
        minute_from=35, minute_to=45, pressure_min=0, pressure_minutes=1, min_shot_rate_total=0.38
    )
    snaps = [SimpleNamespace(minute=40, home_goals=0, away_goals=0, status="1H", stats=snap.stats)]
    points = [pressure.PressurePoint(minute=40, home=0.0, away=0.0)]
    result = alerts.check(config, snaps, points)
    assert result.ok and result.side == "home"
    stricter = config.model_copy(update={"min_shot_rate_total": 0.5})
    assert not alerts.check(stricter, snaps, points).ok


def test_abort_fields_at_default_keep_old_config_hash():
    config = alerts.RuleConfig(minute_from=75, minute_to=88, target="corners_limit_ft")
    dump = config.model_dump()
    assert dump["no_goal_from"] is None
    with_abort = config.model_copy(update={"no_goal_from": 60, "no_goal_to": 65})
    assert replay.config_hash(config) != replay.config_hash(with_abort)
