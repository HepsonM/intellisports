"""Liquidação só com fonte final (aviso de saúde) e medições descritivas das estratégias (12/12/2026)."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.models import LiveSnapshot, Match, Team
from intellisports.services import health, strategies

NOW = datetime(2026, 12, 12, 20, 0, tzinfo=UTC)


def test_measures_break_even_moved_clv_and_best_day():
    day1, day2 = datetime(2026, 12, 8, 22, 0, tzinfo=UTC), datetime(2026, 12, 10, 22, 0, tzinfo=UTC)
    rows = [
        (day1, 1.0, 2.0, 0.5, 0.0, "corners", "pinnacle", None),
        (day1, 1.0, 2.0, 0.5, 0.0, "corners", "pinnacle", 0.02),
        (day2, -1.0, 2.0, 0.5, 0.04, "corners", "pinnacle", -0.02),
        (day2, -1.0, 2.0, 0.5, None, "corners", "pinnacle", None),
    ]
    m = strategies._measures(rows)  # type: ignore[arg-type]
    assert m["break_even"] == pytest.approx(0.5)
    assert m["clv_still_share"] == pytest.approx(0.667) and m["clv_moved"] == pytest.approx(0.04)
    assert m["clv5"] == pytest.approx(0.0) and m["clv5_entries"] == 2
    assert m["best_day"] == {"day": "2026-12-08", "units": 2.0} and m["without_best_day"] == pytest.approx(-2.0)


def test_health_warns_about_finished_games_without_final_snapshot(session_factory):
    with session_factory() as db:
        home, away = Team(country="Spain", name="Real Betis"), Team(country="Spain", name="Getafe")
        db.add_all([home, away])
        db.flush()
        match = Match(
            league="LALIGA", season="2026/27", kickoff_utc=NOW - timedelta(hours=5), home_team_id=home.id,
            away_team_id=away.id, status="finished", source="football_data_org", home_goals=1, away_goals=0,
        )  # fmt: skip
        db.add(match)
        db.flush()
        db.add(
            LiveSnapshot(
                source="api_football",
                match_id=match.id,
                captured_at=NOW - timedelta(hours=4, minutes=30),
                status="1H",
                minute=28,
                extra=None,
                home_goals=0,
                away_goals=0,
                stats={},
            )  # fmt: skip
        )
        db.commit()
        (problem,) = health._without_final(db, NOW)
        assert "sem foto final" in problem["title"] and "parou aos 28'" in problem["body"]
        match.home_corners, match.away_corners = 6, 4  # o CSV chegou: a liquidação usa ele, sem aviso
        db.commit()
        assert health._without_final(db, NOW) == []
