"""Modelo de gols por time no Avaliador: o estado jogo a jogo calcula as mesmas variáveis do lote (tela Linhas), não
prevê antes de ter histórico e devolve uma matriz de placares que soma 1."""

from datetime import UTC, date, datetime, timedelta

import pytest

from intellisports.evaluation.dataset import MatchInfo, MatchResult
from intellisports.forecasting import team_counts
from intellisports.forecasting.counts import CountGame
from intellisports.forecasting.team_goals import OnlineState, TeamGoalsModel


def _games(n=260):
    out = []
    for i in range(n):
        home, away = 1 + i % 8, 1 + (i * 3 + 1) % 8
        if home == away:
            away = 1 + (away % 8)
        out.append(CountGame(i, "L", date(2020, 1, 1) + timedelta(days=i), home, away, i % 4, (i * 7) % 3, 3 + i % 5,
                             2 + i % 4, None))  # fmt: skip
    return out


def test_online_state_matches_the_batch_features():
    games = _games()
    batch = {(r.game.match_id, r.side): r.x for r in team_counts.build_rows(games, {})}
    state = OnlineState()
    checked = 0
    for g in games:  # um jogo por dia: o lote e o online veem o mesmo passado
        feats = state.features(g.league, g.home, g.away, team_counts.MarketFeatures())
        if feats is not None:
            for side in team_counts.SIDES:
                assert feats[side] == pytest.approx(batch[(g.match_id, side)])
                checked += 1
        state.add(g.league, g.home, g.away, g.home_n, g.away_n, g.home_aux, g.away_aux)
    assert checked > 200


def test_model_learns_then_predicts_a_score_matrix():
    model = TeamGoalsModel()
    start = datetime(2020, 1, 1, tzinfo=UTC)
    predicted = 0
    for g in _games(900):
        kickoff = start + timedelta(days=g.match_id)
        info = MatchInfo(
            g.match_id, "L", "2020", kickoff, kickoff - timedelta(hours=6), g.home, g.away, "H", "A", 1, 38
        )
        forecast = model.predict(info)
        if forecast is not None:
            assert forecast.score_matrix is not None and forecast.score_matrix.sum() == pytest.approx(1.0)
            predicted += 1
        stats = {"home_shots_on_target": g.home_aux, "away_shots_on_target": g.away_aux}
        model.update(MatchResult(info, g.home_n, g.away_n, stats))
    assert 0 < predicted < 900  # só depois de juntar histórico
    assert set(model.describe()) == {"home", "away"}


def test_best_named_price_takes_the_best_odd_of_the_named_books_only():
    from intellisports.evaluation.forecast import Forecast
    from intellisports.evaluation.staking import BettingConfig, decide

    kickoff = datetime(2024, 1, 6, 15, tzinfo=UTC)
    book = {
        ("pinnacle", "1x2", 0.0): {"home": 2.00, "draw": 3.60, "away": 4.00},
        ("bet365", "1x2", 0.0): {"home": 2.10, "draw": 3.40, "away": 3.80},
        ("williamhill", "1x2", 0.0): {"home": 2.05, "draw": 3.50, "away": 4.20},
        ("market_max", "1x2", 0.0): {"home": 3.00, "draw": 9.00, "away": 9.00},  # não conta
    }
    info = MatchInfo(1, "EPL", "2023/24", kickoff, kickoff, 1, 2, "H", "A", 1, 38, pre_closing=book)
    fair = {"home": 0.5, "draw": 0.27, "away": 0.23}  # chance justa (referência)
    forecast = Forecast(probabilities={("1x2", 0.0): fair})
    (bet,) = decide(BettingConfig(price_source="best_named", min_edge=0.02), info, forecast, 1000.0, 1000.0)
    assert bet.selection == "home" and bet.odd == 2.10  # 0,5 × 2,10 − 1 = +5%; fora 0,23 × 4,20 − 1 = −3,4%
