"""Regra 4: tetos de risco fixos no código; o usuário só pode apertar."""

import pytest

from intellisports import risk_limits as rl
from intellisports.risk_limits import RiskLimitError, UserRiskLimits


def test_ceilings_match_the_rules():
    assert rl.MAX_STAKE_FRACTION == 0.01
    assert rl.MAX_KELLY_FRACTION == 0.25
    assert rl.MAX_DAILY_LOSS == 0.03
    assert rl.MAX_DRAWDOWN == 0.15
    assert rl.MAX_BETS_PER_MARKET_PER_MATCH == 1
    assert (rl.MIN_ODDS, rl.MAX_ODDS) == (1.40, 5.00)


def test_defaults_are_the_ceilings():
    limits = UserRiskLimits()
    assert limits.stake_fraction == rl.MAX_STAKE_FRACTION
    assert limits.kelly_fraction == rl.MAX_KELLY_FRACTION


def test_tightening_is_allowed():
    limits = UserRiskLimits(
        stake_fraction=0.005,
        kelly_fraction=0.1,
        daily_loss=0.02,
        drawdown=0.1,
        round_exposure=0.03,
        min_odds=1.6,
        max_odds=3.5,
    )
    assert limits.max_odds == 3.5


@pytest.mark.parametrize(
    "field,value",
    [
        ("stake_fraction", 0.011),
        ("stake_fraction", 0.0),
        ("stake_fraction", -0.01),
        ("kelly_fraction", 0.5),
        ("kelly_fraction", 1.0),
        ("daily_loss", 0.04),
        ("drawdown", 0.2),
        ("round_exposure", 0.06),
    ],
)
def test_loosening_is_refused(field, value):
    with pytest.raises(RiskLimitError):
        UserRiskLimits(**{field: value})


@pytest.mark.parametrize("min_odds,max_odds", [(1.2, 3.0), (1.5, 6.0), (3.0, 2.0), (2.0, 2.0)])
def test_odds_range_must_stay_inside_ceiling(min_odds, max_odds):
    with pytest.raises(RiskLimitError):
        UserRiskLimits(min_odds=min_odds, max_odds=max_odds)


def test_limits_are_immutable():
    limits = UserRiskLimits()
    with pytest.raises(AttributeError):
        limits.stake_fraction = 0.5  # type: ignore[misc]
