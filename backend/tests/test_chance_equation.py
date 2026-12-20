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


def _game(home_goals: int, away_goals: int, recent_shots_on: int):
    """Mandante com 15 chutes aos 79'; chutes no gol só nos últimos 10 minutos (`recent_shots_on`)."""
    out = []
    for m in range(1, 80):
        s = _snap(m, m // 5, 0, 1, 0)
        s.stats["home"]["shots_on"] = recent_shots_on if m >= 75 else 0
        s.home_goals, s.away_goals = home_goals, away_goals
        out.append(s)
    return out


def test_hack_v2_score_seen_from_the_team_in_focus_and_recent_activity():
    """Hack v2 (19/12/2026): só empatando ou perdendo por 1; 1+ chute no gol OU APPM recente nos últimos 10 min."""
    base = {
        "minute_from": 75, "minute_to": 88, "pressure_side": "either", "pressure_min": 0, "pressure_minutes": 1,
        "min_cg_total": 15, "focus_score": "level_or_behind_1", "recent_shots_on_or": 1,
    }  # fmt: skip
    config = alerts.RuleConfig.model_validate(base)

    def run(hg: int, ag: int, recent: int) -> bool:
        snaps = _game(hg, ag, recent)
        return alerts.check(config, snaps, pressure.series(pressure.snapshot_points(snaps))).ok

    assert run(0, 0, 1) and run(0, 1, 1)
    assert not run(0, 2, 1)  # perdendo por 2
    assert not run(1, 0, 1)  # o mandante ganhando (o visitante não cumpre a CG)
    assert not run(3, 0, 1)
    assert not run(0, 0, 0)  # sem chute no gol recente e sem APPM (a fonte de teste não tem chutes de dentro da área)
    text = " ".join(alerts.explain(config))
    assert "empatando ou perdendo por 1" in text and "1+ chutes no gol nos últimos 10 min" in text


def test_corners_in_the_last_5_minutes_of_the_team_in_focus():
    """Regras de escanteio do Hack v2 (19/12/2026): 1+ escanteio do time em foco nos últimos 5 minutos."""
    base = {"minute_from": 75, "minute_to": 88, "pressure_side": "either", "pressure_min": 0, "pressure_minutes": 1}
    config = alerts.RuleConfig.model_validate({**base, "min_corners_5": 1})

    def run(corner_at: int) -> bool:
        snaps = [_snap(m, 0, 1 if m >= corner_at else 0) for m in range(1, 80)]
        return alerts.check(config, snaps, pressure.series(pressure.snapshot_points(snaps))).ok

    assert run(76)  # escanteio aos 76', jogo aos 79'
    assert not run(70)  # aos 70': fora dos últimos 5 minutos
    assert "1+ escanteios nos últimos 5 min" in " ".join(alerts.explain(config))


def test_shots_in_the_last_5_minutes_of_the_team_in_focus():
    """Hack Canto com pico (20/12/2026): 1+ chute do time em foco nos últimos 5 minutos."""
    base = {"minute_from": 75, "minute_to": 88, "pressure_side": "either", "pressure_min": 0, "pressure_minutes": 1}
    config = alerts.RuleConfig.model_validate({**base, "min_shots_5": 1})

    def run(shot_at: int) -> bool:
        snaps = [_snap(m, 1 if m >= shot_at else 0, 0) for m in range(1, 80)]
        return alerts.check(config, snaps, pressure.series(pressure.snapshot_points(snaps))).ok

    assert run(77)
    assert not run(70)
    assert "1+ chutes nos últimos 5 min" in " ".join(alerts.explain(config))
