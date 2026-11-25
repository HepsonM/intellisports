import math

import pytest

from intellisports.services.odds_math import InvalidOddsError, implied_probability, overround


def test_implied_probability():
    assert implied_probability(2.5) == pytest.approx(0.4)
    assert implied_probability(1.01) == pytest.approx(0.990099, rel=1e-5)


@pytest.mark.parametrize("odd", [1.0, 0.5, 0.0, -2.0])
def test_invalid_odd(odd):
    with pytest.raises(InvalidOddsError):
        implied_probability(odd)


def test_overround_examples_from_docs():
    assert overround([2.10, 3.40, 3.60]) == pytest.approx(0.0481, abs=1e-4)
    assert overround([1.90, 3.50, 4.20]) == pytest.approx(0.0500, abs=1e-3)
    assert overround([2.0, 2.0]) == pytest.approx(0.0)


def test_overround_needs_two_outcomes():
    with pytest.raises(InvalidOddsError):
        overround([2.0])


# --- remoÃ§Ã£o da margem ---------------------------------------------------------------------------------------------

from intellisports.services.odds_math import DEVIG_METHODS, fair_odds, fair_probabilities  # noqa: E402

TYPICAL = [1.30, 5.50, 11.0]  # favorito forte, empate, zebra (margem de ~5%)


@pytest.mark.parametrize("method", DEVIG_METHODS)
def test_fair_probabilities_sum_to_one(method):
    for odds in (TYPICAL, [2.10, 3.40, 3.60], [1.90, 1.95], [1.01, 30.0]):
        assert sum(fair_probabilities(odds, method)) == pytest.approx(1.0, abs=1e-9)


def test_proportional_is_implied_over_total():
    implied = [1 / o for o in TYPICAL]
    assert fair_probabilities(TYPICAL, "proportional") == pytest.approx([p / sum(implied) for p in implied])


@pytest.mark.parametrize("method", DEVIG_METHODS)
def test_market_without_margin_is_unchanged(method):
    assert fair_probabilities([2.0, 2.0], method) == pytest.approx([0.5, 0.5])
    assert fair_probabilities([1.25, 5.0], method) == pytest.approx([0.8, 0.2])


@pytest.mark.parametrize("method", DEVIG_METHODS)
def test_symmetric_market_splits_evenly(method):
    assert fair_probabilities([1.91, 1.91], method) == pytest.approx([0.5, 0.5])


@pytest.mark.parametrize("method", ["shin", "power"])
def test_shin_and_power_take_more_margin_from_the_longshot(method):
    """O viÃ©s favorito-zebra: comparado ao proporcional, o favorito fica mais provÃ¡vel e a zebra menos."""
    prop = fair_probabilities(TYPICAL, "proportional")
    other = fair_probabilities(TYPICAL, method)
    assert other[0] > prop[0] and other[2] < prop[2]


def test_power_uses_a_single_exponent():
    implied = [1 / o for o in TYPICAL]
    fair = fair_probabilities(TYPICAL, "power")
    exponents = [math.log(f) / math.log(p) for f, p in zip(fair, implied, strict=True)]
    assert max(exponents) - min(exponents) < 1e-9 and exponents[0] > 1


def test_shin_matches_the_model_definition():
    """No modelo de Shin, a probabilidade implÃ­cita Ã© proporcional a sqrt(zÂ·p + (1âˆ’z)Â·pÂ²) para um Ãºnico z."""
    implied = [1 / o for o in TYPICAL]
    fair = fair_probabilities(TYPICAL, "shin")
    # Recupera z pelos dois primeiros resultados e confere que o terceiro obedece ao mesmo z.
    from scipy.optimize import brentq

    def ratio(z, i, j):
        f = lambda p: math.sqrt(z * p + (1 - z) * p * p)  # noqa: E731
        return f(fair[i]) / f(fair[j]) - implied[i] / implied[j]

    z = brentq(lambda z: ratio(z, 0, 2), 1e-9, 0.5)
    assert ratio(z, 1, 2) == pytest.approx(0.0, abs=1e-9)


def test_fair_odds_are_inverse_of_fair_probabilities():
    assert fair_odds([2.0, 2.0]) == pytest.approx([2.0, 2.0])
    assert fair_odds([1.90, 1.90]) == pytest.approx([2.0, 2.0])


def test_unknown_method():
    with pytest.raises(ValueError):
        fair_probabilities([2.0, 2.0], "magic")


# --- plausibilidade ------------------------------------------------------------------------------------------------

from intellisports.services.odds_math import plausible_market  # noqa: E402


def test_plausible_market():
    assert plausible_market("pinnacle", [1.95, 3.6, 4.2])  # margem ~2,9%
    assert not plausible_market("market_avg", [1.97, 4.32])  # o erro real de 2025/26: soma 0,74
    assert not plausible_market("bet365", [1.2, 3.0, 4.0])  # soma 1,42: margem de 42%
    assert plausible_market("betfair_exchange", [2.02, 2.0])  # exchange perto de 100%
    assert not plausible_market("betfair_exchange", [2.5, 2.5])  # 80%: impossível
    assert plausible_market("market_max", [2.5, 2.5])  # a máxima não é casa: não é usada como preço
    assert not plausible_market("pinnacle", [1.0, 3.0])  # odd inválida
