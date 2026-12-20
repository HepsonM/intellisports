"""Corrida aos 7 e 9 escanteios (pedido do usuário, 19/12/2026): favorito em foco, empatando ou perdendo, pico de
pressão no 1º tempo, escanteios a mais no intervalo e faixa de odd."""

from types import SimpleNamespace

from intellisports.services import alerts, pressure, replay


def _snap(minute: int, hg: int, ag: int, status: str, home_c: int = 0, away_c: int = 0) -> SimpleNamespace:
    stats = {"home": {"corners": home_c}, "away": {"corners": away_c}}
    return SimpleNamespace(minute=minute, home_goals=hg, away_goals=ag, status=status, stats=stats)


def _points(home_peak: float) -> list[pressure.PressurePoint]:
    return [pressure.PressurePoint(minute=30, home=home_peak, away=10.0)] + [
        pressure.PressurePoint(minute=m, home=5.0, away=5.0) for m in (45, 47)
    ]


def test_favorite_level_or_behind_with_first_half_peak():
    config = alerts.RuleConfig(
        minute_from=46,
        minute_to=52,
        pressure_side="favorite",
        pressure_min=0,
        pressure_minutes=1,
        focus_score="level_or_behind",
        min_peak_pressure_ht=70,
        target="corner_race",
        race_n=7,
    )
    snaps = [_snap(45, 0, 2, "HT"), _snap(47, 0, 2, "2H")]
    result = alerts.check(config, snaps, _points(75), favorite="home")
    assert result.ok and result.side == "home"  # perdendo por 2 também vale
    assert not alerts.check(config, snaps, _points(60), favorite="home").ok  # pico baixo no 1º tempo
    assert not alerts.check(config, snaps, _points(75), favorite=None).ok  # sem favorito, não entra
    ahead = [_snap(45, 1, 0, "HT"), _snap(47, 1, 0, "2H")]
    assert not alerts.check(config, ahead, _points(75), favorite="home").ok  # favorito ganhando


def test_corner_lead_at_halftime():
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
    snaps = [_snap(45, 0, 0, "HT", 1, 4), _snap(47, 0, 0, "2H", 1, 4)]
    result = alerts.check(config, snaps, _points(0))
    assert result.ok and result.side == "away"
    level = [_snap(45, 0, 0, "HT", 3, 4), _snap(47, 0, 0, "2H", 3, 4)]
    assert not alerts.check(config, level, _points(0)).ok


def test_odd_range_and_old_hash():
    config = alerts.RuleConfig(target="corner_race", min_odd=3.5, max_odd=6.0)
    assert alerts.price_ok(config, 4.0)
    assert not alerts.price_ok(config, 3.4) and not alerts.price_ok(config, 6.5)
    plain = alerts.RuleConfig(target="corner_race")
    dump = plain.model_dump()
    for key in ("max_odd", "min_corner_lead_ht", "min_peak_pressure_ht"):
        dump.pop(key)
    assert replay.config_hash(plain) == replay.config_hash(alerts.RuleConfig.model_validate(dump))
