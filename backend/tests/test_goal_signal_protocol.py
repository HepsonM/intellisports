"""Quando o gol tende a sair: sem vazamento (sinais só até o minuto), janela certa, ajuste e teste pareado."""

import random
from types import SimpleNamespace

import numpy as np

from intellisports.forecasting import live_goals as lg
from intellisports.services import goal_signal_protocol as gs

FLAT = lg.Params(bucket=[0.0] * 8, state=[[0.0] * 4 for _ in range(3)], red_own=0.0, red_opp=0.0)


def _snap(minute, status, home_shots_on):
    stats = {"home": {"shots_on": home_shots_on, "shots": home_shots_on * 2}, "away": {"shots_on": 0, "shots": 1}}
    return SimpleNamespace(minute=minute, status=status, stats=stats)


def _goal(minute, side="home", detail="Normal Goal"):
    return SimpleNamespace(minute=minute, side=side, type="Goal", detail=detail)


def test_signals_use_only_the_past_and_goal_window_is_next_ten_minutes():
    snaps = [_snap(m, "1H", 0) for m in range(1, 46)] + [_snap(m, "2H", 0 if m <= 55 else 9) for m in range(46, 91)]
    events = [_goal(62), _goal(80, "away", "Missed Penalty")]
    rows = gs.observations(FLAT, (1.4, 1.1), snaps, events)
    by = {(r["checkpoint"], r["side"]): r for r in rows}
    assert by[("2H 55", "home")]["shots_on_10"] == 0  # os 9 chutes no gol vêm depois do minuto 55
    assert by[("2H 60", "home")]["shots_on_10"] == 9
    assert by[("2H 55", "home")]["scored"] == 1 and by[("2H 60", "home")]["scored"] == 1  # gol aos 62
    assert by[("2H 65", "home")]["scored"] == 0 and by[("2H 50", "home")]["scored"] == 0
    assert by[("2H 70", "away")]["scored"] == 0  # pênalti perdido não é gol
    assert 0.05 < by[("2H 55", "home")]["base"] < 0.25


def test_stale_snapshot_is_skipped():
    snaps = [_snap(m, "1H", 0) for m in range(1, 13)]  # a coleta parou no minuto 12
    rows = gs.observations(FLAT, (1.4, 1.1), snaps, [])
    assert {r["checkpoint"] for r in rows} == {"1H 10"}


def test_fit_finds_signal_and_paired_test_rewards_it():
    rng = random.Random(3)  # noqa: S311 - simulação
    games = []
    for g in range(300):
        rows = []
        for _ in range(22):
            shots = rng.choice([0, 0, 0, 1, 2, 4])
            base = 0.12
            true = 1 / (1 + np.exp(-(np.log(base / (1 - base)) + 0.5 * shots)))
            rows.append({"base": base, "scored": int(rng.random() < true), "pressure_own": 40, "pressure_opp": 40,
                         "shots_on_10": shots, "shots_10": 0, "xg_10": 0, "corners_10": 0})  # fmt: skip
        games.append({"match_id": g, "kickoff": f"2026-12-{g:04d}", "rows": rows})
    beta = gs.fit([r for g in games[:150] for r in g["rows"]])
    assert beta[3] > 0.6  # peso dos chutes no gol (escala 3): 0,5 × 3 = 1,5
    result = gs.evaluate(beta, games[150:], complete=True)
    assert result["verdict"] == "approved" and result["gain"] > 0
    noise = [{**g, "rows": [{**r, "shots_on_10": 0} for r in g["rows"]]} for g in games[150:]]
    assert gs.evaluate([0.0] * 7, noise, complete=False)["verdict"] == "inconclusive"
