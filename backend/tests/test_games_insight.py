"""Leitura do jogo na Hoje: chance do mercado sem margem antes do apito e, no fim, a que ele dava ao resultado."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.models import Match, PrematchOdds, Team
from intellisports.services import games

KICKOFF = datetime(2026, 11, 30, 19, 45, tzinfo=UTC)


def _match(db, status="scheduled", score=(None, None)):
    home, away = Team(country="Italy", name="Cagliari"), Team(country="Italy", name="Milan")
    db.add_all([home, away])
    db.flush()
    m = Match(league="SERIE_A", season="2026/27", kickoff_utc=KICKOFF, home_team_id=home.id, away_team_id=away.id,
              status=status, home_goals=score[0], away_goals=score[1], source="api_football")  # fmt: skip
    db.add(m)
    db.flush()
    return m


def test_market_fair_from_pinnacle_before_kickoff_and_result_probability(session_factory):
    with session_factory() as db:
        m = _match(db, "finished", (0, 2))
        db.add(PrematchOdds(match_id=m.id, source="api_football", captured_at=KICKOFF - timedelta(hours=1), books=6,
                            prices={"pinnacle": {"1x2": {"home": 4.8, "draw": 3.6, "away": 1.82}}}))  # fmt: skip
        db.commit()
        state = {"status": "finished", "home_goals": 0, "away_goals": 2}
        got = games._insight(db, m, state)
        assert got["market"]["book"] == "Pinnacle"
        assert got["market"]["home"] + got["market"]["draw"] + got["market"]["away"] == pytest.approx(1, abs=0.002)
        assert got["result"] == "away" and got["result_prob"] == got["market"]["away"] > 0.5
        assert got["live"] is None


def test_odds_after_kickoff_are_not_used(session_factory):
    with session_factory() as db:
        m = _match(db)
        db.add(PrematchOdds(match_id=m.id, source="api_football", captured_at=KICKOFF + timedelta(minutes=5), books=6,
                            prices={"pinnacle": {"1x2": {"home": 4.8, "draw": 3.6, "away": 1.82}}}))  # fmt: skip
        db.commit()
        assert games._market_1x2(db, m) is None
