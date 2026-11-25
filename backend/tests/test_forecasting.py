"""Modelos pré-jogo: Elo, Dixon-Coles e a liquidação vetorizada usada pela matriz de placares."""

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest
from pydantic import ValidationError

from intellisports.evaluation.config import TrialConfig
from intellisports.evaluation.dataset import MatchInfo, MatchResult
from intellisports.evaluation.forecast import Forecast
from intellisports.evaluation.settlement import outcome_grids, profit
from intellisports.forecasting import elo as elo_module
from intellisports.forecasting.dixon_coles import DixonColesModel, score_matrix, tau
from intellisports.forecasting.elo import EloModel, _goal_weight

START = datetime(2018, 8, 10, 12, tzinfo=UTC)


def _info(match_id: int, home: int, away: int, when: datetime, season: str = "2018/19", league: str = "EPL"):
    return MatchInfo(
        id=match_id,
        league=league,
        season=season,
        kickoff_utc=when,
        decision_utc=when - timedelta(hours=3),
        home_team_id=home,
        away_team_id=away,
        home=str(home),
        away=str(away),
        round=1,
        rounds_total=38,
    )


def _play(model, info: MatchInfo, home_goals: int, away_goals: int):
    forecast = model.predict(info)
    model.update(MatchResult(info, home_goals, away_goals))
    return forecast


# --- liquidação vetorizada ------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("market", "line", "selection"),
    [("1x2", 0.0, "draw"), ("ou", 2.5, "over"), ("ou", 2.75, "under"), ("ah", -0.25, "home"), ("ah", 1.0, "away")],
)
def test_outcome_grids_match_settlement(market, line, selection):
    won, lost = outcome_grids(market, line, selection, 6)
    for i in range(6):
        for j in range(6):
            for odd in (1.5, 2.2):
                assert won[i, j] * (odd - 1) - lost[i, j] == pytest.approx(profit(market, line, selection, odd, i, j))


def test_matrix_expected_profit_equals_brute_force():
    matrix = score_matrix(1.6, 1.1, -0.05)
    forecast = Forecast(score_matrix=matrix)
    brute = sum(p * profit("ah", -0.75, "home", 1.95, i, j) for (i, j), p in np.ndenumerate(matrix))
    assert forecast.expected_profit("ah", -0.75, "home", 1.95) == pytest.approx(brute)
    one_x_two = forecast.one_x_two()
    assert one_x_two is not None and sum(one_x_two) == pytest.approx(1.0)


# --- Elo ------------------------------------------------------------------------------------------------------------


def test_goal_weight():
    assert [_goal_weight(d) for d in (0, 1, -1, 2, 3, 5)] == [1.0, 1.0, 1.0, 1.5, 14 / 8, 16 / 8]


def test_elo_update_is_zero_sum_and_rewards_upsets_more():
    model = EloModel()
    _play(model, _info(1, 1, 2, START), 1, 0)
    ratings = model.ratings["EPL"]
    assert ratings[1] + ratings[2] == pytest.approx(3000.0)
    gain_home_win = ratings[1] - 1500
    model2 = EloModel()
    _play(model2, _info(1, 1, 2, START), 0, 1)
    gain_away_win = model2.ratings["EPL"][2] - 1500
    assert gain_away_win > gain_home_win > 0  # vencer fora (contra a vantagem de casa) vale mais


def test_elo_season_regression_and_newcomers():
    model = EloModel()
    teams = list(range(1, 7))
    when = START
    for week in range(10):  # time 1 vence sempre, time 6 perde sempre
        for h, a in ((1, 6), (2, 5), (3, 4)):
            _play(model, _info(week * 10 + h, h, a, when), 2 if h == 1 else 1, 0 if h == 1 else 1)
        when += timedelta(days=7)
    before = dict(model.ratings["EPL"])
    worst3 = sorted(before[t] for t in teams)[:3]
    # Nova temporada: o time 6 caiu e o 9 subiu.
    _play(model, _info(500, 1, 9, when + timedelta(days=60), season="2019/20"), 1, 1)
    after = model.ratings["EPL"]
    mean = np.mean([before[t] for t in teams])
    expected_mean_worst = np.mean([r + (mean - r) / 3 for r in worst3])
    assert after[9] != 1500 and abs(after[9] - expected_mean_worst) < 40  # herdou ~ a média dos 3 piores
    assert abs(after[1] - mean) < abs(before[1] - mean)  # o melhor voltou 1/3 em direção à média


def test_elo_needs_history_before_predicting(monkeypatch):
    monkeypatch.setattr(elo_module, "MIN_HISTORY_FOR_FIT", 30)
    model = EloModel()
    rng = np.random.default_rng(3)
    strength = {t: s for t, s in zip(range(1, 9), np.linspace(1.6, 0.6, 8), strict=True)}
    first = None
    when = START
    for k in range(60):
        h, a = rng.choice(list(strength), 2, replace=False)
        forecast = _play(
            model, _info(k, int(h), int(a), when), int(rng.poisson(strength[h])), int(rng.poisson(strength[a]))
        )
        if k == 0:
            first = forecast
        when += timedelta(days=3)
    assert first is None  # sem jogos suficientes, o Elo não arrisca probabilidade
    strong_home = model.predict(_info(999, 1, 8, when))
    weak_home = model.predict(_info(998, 8, 1, when))
    assert strong_home is not None and weak_home is not None
    p_strong = strong_home.probabilities[("1x2", 0.0)]
    assert sum(p_strong.values()) == pytest.approx(1.0)
    assert p_strong["home"] > weak_home.probabilities[("1x2", 0.0)]["home"]


# --- Dixon-Coles ----------------------------------------------------------------------------------------------------


def test_tau_only_touches_low_scores():
    x = np.array([0, 0, 1, 1, 2])
    y = np.array([0, 1, 0, 1, 2])
    values = tau(x, y, np.full(5, 1.5), np.full(5, 1.0), 0.1)
    assert values.tolist() == pytest.approx([1 - 0.15, 1.15, 1.1, 0.9, 1.0])


def test_score_matrix_is_a_distribution_and_rho_moves_draws():
    plain, corrected = score_matrix(1.4, 1.1, 0.0), score_matrix(1.4, 1.1, -0.1)
    assert plain.sum() == pytest.approx(1.0) and corrected.sum() == pytest.approx(1.0)
    assert corrected[0, 0] > plain[0, 0] and corrected[1, 1] > plain[1, 1]  # rho negativo: mais 0×0 e 1×1


def test_dixon_coles_recovers_known_strengths():
    """Liga simulada com ataques conhecidos: o time de ataque forte precisa sair com λ maior em casa."""
    rng = np.random.default_rng(11)
    attack = {1: 0.4, 2: 0.2, 3: 0.0, 4: 0.0, 5: -0.2, 6: -0.4}
    defence = {t: -a / 2 for t, a in attack.items()}
    model = DixonColesModel()
    when = START
    match_id = 0
    for _ in range(14):  # 14 voltas completas: 420 jogos
        for h in attack:
            for a in attack:
                if h == a:
                    continue
                lam = np.exp(0.3 + attack[h] + defence[a])
                mu = np.exp(attack[a] + defence[h])
                match_id += 1
                model.update(MatchResult(_info(match_id, h, a, when), int(rng.poisson(lam)), int(rng.poisson(mu))))
                when += timedelta(hours=20)
    forecast = model.predict(_info(10_000, 1, 6, when + timedelta(days=1)))
    reverse = model.predict(_info(10_001, 6, 1, when + timedelta(days=1)))
    assert forecast is not None and reverse is not None
    fit = model.fits["EPL"][1]
    assert fit.attack[1] > fit.attack[3] > fit.attack[6]
    assert fit.gamma == pytest.approx(0.3, abs=0.15)
    p_home = forecast.probability("1x2", 0.0, "home")
    assert p_home > 0.6 and p_home > reverse.probability("1x2", 0.0, "home")


def test_dixon_coles_waits_for_enough_matches():
    model = DixonColesModel()
    assert _play(model, _info(1, 1, 2, START), 1, 0) is None


# --- pré-registro dos modelos ---------------------------------------------------------------------------------------


def _model_config(**changes):
    base = {
        "kind": "model",
        "model": {"name": "elo"},
        "leagues": ["EPL"],
        "warmup_seasons": ["2016/17"],
        "evaluation_seasons": ["2017/18"],
    }
    return TrialConfig.model_validate({**base, **changes})


def test_real_models_count_and_cannot_hide_as_controls():
    assert _model_config().kind == "model"
    with pytest.raises(ValidationError):
        _model_config(kind="control")
    with pytest.raises(ValidationError):
        _model_config(model={"name": "dixon_coles", "params": {"magic": 1}})
    assert _model_config(model={"name": "dixon_coles", "params": {"xi": 0.002}}).model.params == {"xi": 0.002}
