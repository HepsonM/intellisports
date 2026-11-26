"""Pré-registro do escanteio nos 10 minutos: calibração congelada, regra de aposta, resultado escondido e N."""

import math
from datetime import UTC, datetime, timedelta

import pytest

from intellisports.evaluation.trials import trial_count
from intellisports.models import User
from intellisports.services import early_corners_protocol as ecp
from intellisports.services.observation import ObservationError

NOW = datetime(2026, 11, 26, 21, 0, tzinfo=UTC)


def _game(i, happened, lam=9.0, fair=0.6, over=1.55, under=2.4):
    return ecp.Game(i, NOW + timedelta(hours=i), lam, fair, over, under, happened)


def test_calibration_matches_the_observed_rate():
    games = [_game(i, i % 2 == 0) for i in range(100)]  # 50% de escanteio até os 10'
    m = ecp.calibrate(games)
    assert 1 - math.exp(-m * 9.0 * 10 / 90) == pytest.approx(0.5, abs=0.001)


def test_bets_only_where_estimate_and_house_disagree_by_five_points():
    m = -math.log(1 - 0.5) / (9.0 * 10 / 90)  # estimativa de 50%
    games = [_game(1, True, fair=0.60), _game(2, False, fair=0.53), _game(3, True, fair=0.44)]
    placed = ecp.bets(games, m)
    assert [(b["match_id"], b["side"], b["won"]) for b in placed] == [(1, "under", False), (3, "over", True)]
    assert placed[0]["profit"] == -1.0 and placed[1]["profit"] == pytest.approx(0.55)


def test_evaluate_verdicts():
    winners = [{"side": "over", "won": True, "profit": 0.9} for _ in range(80)]
    losers = [{"side": "over", "won": False, "profit": -1.0} for _ in range(40)]
    assert ecp.evaluate(winners + losers, complete=True)["verdict"] == "approved"
    assert ecp.evaluate(winners[:50] + losers[:10], complete=True)["verdict"] == "rejected"  # menos de 100 apostas
    assert ecp.evaluate(winners + losers, complete=False)["verdict"] == "inconclusive"


def test_section_hides_result_freezes_calibration_and_counts_in_n(session_factory, monkeypatch):
    with session_factory() as db:
        user = User(email="e@exemplo.com", password_hash="x", adult_confirmed_at=NOW)
        db.add(user)
        db.commit()
        before = trial_count(db, user.id)
        ecp.register(db, user, NOW)
        assert trial_count(db, user.id) == before + 1
        with pytest.raises(ObservationError):
            ecp.register(db, user, NOW)

        games = [_game(i, i % 2 == 0) for i in range(100)]
        monkeypatch.setattr(ecp, "sample", lambda db, since: (games, 3))
        view = ecp.section(db, user.id, NOW)
        assert view["calibration_games"] == 100 and view["test_games"] == 0 and view["result"] is None
        m = view["calibration"]["m"]

        # Os jogos do teste não mexem no fator, e o resultado só aparece com os 300.
        games = games + [_game(100 + i, True) for i in range(299)]
        view = ecp.section(db, user.id, NOW)
        assert view["calibration"]["m"] == m and view["result"] is None and not view["ready"]
        games = games + [_game(999, True)]
        view = ecp.section(db, user.id, NOW)
        assert view["ready"] and view["result"]["bets"] > 0
        frozen = view["result"]
        games = games + [_game(1000, False)]
        assert ecp.section(db, user.id, NOW)["result"] == frozen  # congelado
