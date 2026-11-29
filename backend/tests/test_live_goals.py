"""Modelo ao vivo v2: relógio, sem vazamento, probabilidades coerentes e ajuste que recupera o ritmo simulado."""

import math
import random

import pytest

from intellisports.forecasting import live_goals as lg
from intellisports.services import live_model

FLAT = lg.Params(bucket=[0.0] * 8, state=[[0.0] * 4 for _ in range(3)], red_own=0.0, red_opp=0.0)


def test_clock_steps():
    assert lg.step_of(1, 0) == 0 and lg.step_of(45, 0) == 44
    assert lg.FIRST_HALF_STOPPAGE <= lg.step_of(45, 3) < lg.SECOND_HALF_START
    assert lg.step_of(46, 0) == lg.SECOND_HALF_START and lg.step_of(90, 0) == lg.SECOND_HALF_STOPPAGE - 1
    assert lg.step_of(90, 6) >= lg.SECOND_HALF_STOPPAGE
    # O que já aconteceu fica antes do passo de partida (nada do futuro, nada do passado de novo).
    assert lg.step_of(30, 0) < lg.start_step("1H", 30, None) == 30
    assert lg.start_step("HT", 45, None) == lg.SECOND_HALF_START
    assert lg.step_of(60, 0) < lg.start_step("2H", 60, None) <= lg.step_of(61, 0)


def test_outlook_is_a_distribution_and_matches_flat_poisson():
    o = lg.outlook(FLAT, 1.5, 1.1, 0, 0, 0)
    assert o.home + o.draw + o.away == pytest.approx(1.0, abs=1e-9)
    assert o.next_goal_home + o.next_goal_away + o.no_more_goals == pytest.approx(1.0, abs=1e-6)
    # Ritmo plano: ~90 minutos + 2 trechos de acréscimo de "1 minuto" → λ × 92/90 gols esperados.
    assert o.expected_home == pytest.approx(1.5 * 92 / 90, rel=1e-3)
    assert o.no_more_goals == pytest.approx(math.exp(-(1.5 + 1.1) * 92 / 90), rel=1e-3)


def test_red_card_and_late_lead():
    params = lg.Params(bucket=[0.0] * 8, state=[[0.0] * 4 for _ in range(3)], red_own=math.log(0.6),
                       red_opp=math.log(1.8))  # fmt: skip
    start = lg.start_step("2H", 60, None)
    even = lg.outlook(params, 1.4, 1.4, start, 0, 0)
    red = lg.outlook(params, 1.4, 1.4, start, 0, 0, red_home=1)
    assert red.away > even.away and red.next_goal_away > red.next_goal_home
    late = lg.outlook(FLAT, 1.4, 1.2, lg.start_step("2H", 88, None), 1, 0)
    assert late.home > 0.85 and late.no_more_goals > 0.8


def test_display_falls_back_to_v1_when_finished():
    v1 = live_model.probabilities(1.4, 1.2, 90, 2, 1, finished=True)
    shown = live_model.display_probabilities(1.4, 1.2, "FT", 90, None, 2, 1, finished=True)
    assert shown == v1


def test_fit_recovers_simulated_rhythm():
    rng = random.Random(7)  # noqa: S311 - simulação, não criptografia
    truth = [math.log(r) for r in (0.8, 0.9, 0.95, 2.5, 1.0, 1.05, 1.05, 5.0)]
    games = []
    for _ in range(4000):
        lh, la = rng.uniform(0.9, 2.0), rng.uniform(0.7, 1.6)
        goals = []
        for step in lg.STEPS:
            for side, lam in (("home", lh), ("away", la)):
                rate = lam * math.exp(truth[step.bucket]) * step.exposure / 90
                if rng.random() < 1 - math.exp(-rate):
                    goals.append((step.index, side))
        games.append(lg.GameEvents(lh, la, goals, []))
    params, info = lg.fit(games)
    assert info["goals"] > 8000
    for got, want in zip(params.bucket, truth, strict=True):
        assert math.exp(got) == pytest.approx(math.exp(want), rel=0.15)
    assert all(abs(v) < 0.15 for row in params.state for v in row)  # placar não muda nada na simulação
