"""Modelo 6: o xG entra no lugar dos chutes no gol, só depois do apito, e o modelo não prevê nem treina sem xG."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.evaluation.dataset import MatchInfo, MatchResult
from intellisports.forecasting.team_counts import MarketFeatures
from intellisports.forecasting.team_goals import MIN_XG_GAMES, OnlineState, TeamGoalsModel, _aux


def _info(i: int, home: int, away: int) -> MatchInfo:
    kickoff = datetime(2022, 8, 1, tzinfo=UTC) + timedelta(days=i)
    return MatchInfo(i, "L", "2022/23", kickoff, kickoff - timedelta(hours=6), home, away, "H", "A", 1, 38)


def _pair(i: int) -> tuple[int, int]:
    home, away = 1 + i % 8, 1 + (i * 3 + 1) % 8
    return (home, 1 + away % 8) if home == away else (home, away)


def test_xg_is_read_as_float_and_unknown_aux_is_refused():
    stats = {"home_xg": 1.37, "away_xg": None, "home_shots_on_target": 4.0}
    assert _aux(stats, "home", "xg") == pytest.approx(1.37)
    assert _aux(stats, "away", "xg") is None
    assert _aux(stats, "home") == 4
    with pytest.raises(ValueError):
        TeamGoalsModel(aux="corners")


def test_no_features_until_league_and_both_teams_have_xg():
    state = OnlineState()
    for i in range(150):  # liga com histórico de gols, mas sem xG nenhum
        home, away = _pair(i)
        state.add("L", home, away, i % 3, i % 2, None, None)
    assert state.features("L", 1, 2, MarketFeatures()) is not None  # Modelo 4: sem exigência
    assert state.features("L", 1, 2, MarketFeatures(), MIN_XG_GAMES) is None
    for i in range(150, 260):
        home, away = _pair(i)
        state.add("L", home, away, i % 3, i % 2, 0.4 + home / 5, 0.4 + away / 5)  # time 8 cria mais que o 1
    feats = state.features("L", 8, 1, MarketFeatures(), MIN_XG_GAMES)
    assert feats is not None and feats["home"]["aux"] > 0 > feats["away"]["aux"]


def test_xg_model_never_trains_on_matches_without_xg():
    model = TeamGoalsModel(aux="xg")
    for i in range(400):  # metade sem xG, metade com
        home, away = _pair(i)
        info = _info(i, home, away)
        model.predict(info)
        xg = (0.4 + home / 5, 0.3 + away / 5) if i >= 200 else (None, None)
        model.update(MatchResult(info, i % 4, (i * 7) % 3, {"home_xg": xg[0], "away_xg": xg[1]}))
    plain = TeamGoalsModel()
    for i in range(400):
        home, away = _pair(i)
        info = _info(i, home, away)
        plain.predict(info)
        plain.update(MatchResult(info, i % 4, (i * 7) % 3, {}))
    assert 0 < len(model.targets["home"]) < len(plain.targets["home"])
    # toda linha de treino do Modelo 6 vem de um jogo em que os dois times já tinham xG
    assert all(row[3] != 0.0 or row[4] != 0.0 for row in model.rows["home"])


def test_xg_of_a_match_is_not_seen_before_its_whistle():
    model = TeamGoalsModel(aux="xg")
    for i in range(300):
        home, away = _pair(i)
        info = _info(i, home, away)
        model.predict(info)
        model.update(MatchResult(info, 1, 1, {"home_xg": 1.0, "away_xg": 1.0}))
    info = _info(300, 1, 2)
    before = model.state.features("L", 1, 2, MarketFeatures(), MIN_XG_GAMES)
    model.predict(info)
    assert model.pending[300] == before  # a previsão usa o estado de antes; o xG do jogo 300 ainda não existe
    model.update(MatchResult(info, 1, 1, {"home_xg": 4.0, "away_xg": 0.1}))
    after = model.state.features("L", 1, 2, MarketFeatures(), MIN_XG_GAMES)
    assert after is not None and before is not None and after["home"]["aux"] > before["home"]["aux"]
