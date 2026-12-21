"""Estratégia 7: aposta no adversário quando só um dos times é popular; dois ou nenhum, sem entrada."""

from datetime import UTC, datetime

from intellisports.evaluation.dataset import MatchInfo
from intellisports.forecasting.popular_teams import POPULAR, PopularTeamsModel


def _info(home: str, away: str, league: str = "EPL") -> MatchInfo:
    kickoff = datetime(2024, 3, 2, 15, tzinfo=UTC)
    return MatchInfo(
        id=1, league=league, season="2023/24", kickoff_utc=kickoff, decision_utc=kickoff, home_team_id=1,
        away_team_id=2, home=home, away=away, round=20, rounds_total=38, pre_closing={},
    )  # fmt: skip


def test_bets_against_the_popular_side():
    model = PopularTeamsModel()
    assert model.predict(_info("Man United", "Burnley")).picks == {"1x2": "away"}
    assert model.predict(_info("Burnley", "Liverpool")).picks == {"1x2": "home"}
    assert model.predict(_info("Arsenal", "Chelsea")) is None  # dois populares
    assert model.predict(_info("Burnley", "Fulham")) is None  # nenhum
    assert model.predict(_info("Juventus", "Burnley", league="EPL")) is None  # a lista é por liga


def test_list_only_has_teams_of_the_league():
    assert all(len(names) >= 2 for names in POPULAR.values())
