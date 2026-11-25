"""Contexto da tabela: quem ainda disputa algo, calculado só com jogos já disputados."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.evaluation.dataset import MatchInfo, MatchResult
from intellisports.evaluation.forecast import Forecast
from intellisports.evaluation.staking import BettingConfig, decide
from intellisports.forecasting.table_context import (
    TableContextModel,
    boundaries,
    has_nothing_to_play_for,
    possible_positions,
)

GAMES = 38  # liga de 20 times


def _table(points: list[int], played: int = 36) -> dict[int, tuple[int, int]]:
    """Times 1..20 com os pontos dados (em ordem de classificação), todos com o mesmo número de jogos."""
    return {i + 1: (p, played) for i, p in enumerate(points)}


# Duas rodadas para o fim (6 pontos em jogo). Pontos do 1º ao 20º.
LATE = [90, 80, 75, 70, 60, 58, 56, 52, 51, 50, 49, 48, 47, 46, 45, 40, 38, 36, 30, 20]


def test_boundaries():
    assert boundaries(20) == [1, 4, 6, 17] and boundaries(18) == [1, 4, 6, 15]
    assert boundaries(20, "BRASILEIRAO") == [1, 4, 6, 12, 16]  # G4, G6, Sul-Americana e Z4 (caem quatro)


def test_possible_positions():
    table = _table(LATE)
    assert possible_positions(table, 1, GAMES) == (1, 1)  # campeão: ninguém alcança 90
    assert possible_positions(table, 20, GAMES) == (20, 20)  # 20 + 6 = 26 < 30 do 19º: já caiu
    # 50 pontos: no máximo 56; seis times já têm mais que 56 (melhor = 7º); cinco não alcançam mais 50 (pior = 15º).
    assert possible_positions(table, 10, GAMES) == (7, 15)


def test_who_has_nothing_to_play_for():
    table = _table(LATE)
    assert has_nothing_to_play_for(table, 1, GAMES)  # campeão decidido: não muda mais nada
    assert has_nothing_to_play_for(table, 10, GAMES)  # meio da tabela: sem Europa e sem risco
    assert not has_nothing_to_play_for(table, 6, GAMES)  # 58: ainda briga pela vaga europeia (6º)
    assert not has_nothing_to_play_for(table, 17, GAMES)  # 38: ainda pode cair
    assert not has_nothing_to_play_for(table, 18, GAMES)  # 36: ainda pode escapar


def test_early_season_everyone_plays_for_something():
    table = _table([20 - i for i in range(20)], played=10)
    assert not any(has_nothing_to_play_for(table, t, GAMES) for t in table)


def _info(match_id: int, home: int, away: int, when: datetime, rounds_total: int = 4) -> MatchInfo:
    return MatchInfo(
        id=match_id,
        league="EPL",
        season="2018/19",
        kickoff_utc=when,
        decision_utc=when - timedelta(hours=3),
        home_team_id=home,
        away_team_id=away,
        home=str(home),
        away=str(away),
        round=1,
        rounds_total=rounds_total,
        pre_closing={("market_avg", "1x2", 0.0): {"home": 2.4, "draw": 3.3, "away": 3.0}},
    )


def test_model_picks_the_motivated_side_only_when_exactly_one_is_done(monkeypatch):
    # Liga mínima de 3 times (4 jogos cada); fronteiras simplificadas: só o título (posição 1).
    monkeypatch.setattr("intellisports.forecasting.table_context.boundaries", lambda n, league="": [1])
    model = TableContextModel()
    when = datetime(2019, 4, 1, tzinfo=UTC)
    assert model.predict(_info(1, 1, 2, when)) is None  # tabela vazia
    for i, (h, a, hg, ag) in enumerate([(1, 2, 3, 0), (3, 1, 0, 2), (2, 3, 1, 1)]):
        model.update(MatchResult(_info(10 + i, h, a, when), hg, ag))
    # Time 1: 6 pontos e 2 jogos; times 2 e 3: 1 ponto. Com 2 jogos restantes, 1 + 6 = 7 > 6: o título segue aberto.
    assert model.predict(_info(2, 2, 3, when)) is None  # os dois ainda podem ser campeões
    model.update(MatchResult(_info(20, 1, 3, when), 1, 0))  # time 1 chega a 9 com 3 jogos; 2 e 3 não alcançam mais
    # Agora o time 1 é campeão (sem objetivo) e o 2 ainda... também não alcança 9: 1 + 3×2 = 7 < 9.
    assert model.predict(_info(3, 1, 2, when)) is None  # nenhum dos dois disputa nada
    # Fronteira extra entre 2º e 3º: o time 2 e o 3 brigam pelo 2º; o 1 já está decidido.
    monkeypatch.setattr("intellisports.forecasting.table_context.boundaries", lambda n, league="": [1, 2])
    forecast = model.predict(_info(4, 1, 2, when))
    assert forecast is not None and forecast.picks == {"1x2": "away"}


def test_pick_rule_bets_the_indicated_selection():
    info = _info(1, 1, 2, datetime(2019, 4, 1, tzinfo=UTC))
    (bet,) = decide(BettingConfig(rule="pick"), info, Forecast(picks={"1x2": "away"}), 1000, 1000)
    assert (bet.selection, bet.odd, bet.stake, bet.expected_profit) == ("away", 3.0, 10.0, None)
    assert decide(BettingConfig(rule="pick"), info, None, 1000, 1000) == []


def test_invalid_pick_is_rejected():
    with pytest.raises(ValueError):
        Forecast(picks={"1x2": "over"})


def test_research_boundaries():
    assert boundaries(24, "CHAMPIONSHIP") == [2, 6, 21]  # 22º a 24º caem
    assert boundaries(24, "LEAGUE_TWO") == [3, 7, 22]  # só 23º e 24º caem
    assert boundaries(20, "SERIE_B") == [2, 8, 15]  # 16º a 20º correm risco (playout e queda direta)
    assert boundaries(18, "EREDIVISIE") == [1, 2, 4, 8, 15]


def test_away_only_side(monkeypatch):
    monkeypatch.setattr("intellisports.forecasting.table_context.boundaries", lambda n, league="": [1, 2])
    when = datetime(2019, 4, 1, tzinfo=UTC)
    model = TableContextModel(side="away")
    for i, (h, a, hg, ag) in enumerate([(1, 2, 3, 0), (3, 1, 0, 2), (2, 3, 1, 1), (1, 3, 1, 0)]):
        model.update(MatchResult(_info(10 + i, h, a, when), hg, ag))
    # Time 1 decidido (campeão), 2 e 3 brigam pelo 2º. Motivado fora: indica; motivado em casa: não.
    assert model.predict(_info(4, 1, 2, when)).picks == {"1x2": "away"}
    assert model.predict(_info(5, 2, 1, when)) is None
    with pytest.raises(ValueError):
        TableContextModel(side="sideways")
