"""Ampliação das competições (15/12/2026): estudos seguem nas 11 originais; histórico criado pela API-Football."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from intellisports.models import Match, Team
from intellisports.services import api_football, live_feed, observation
from intellisports.services import api_football_history as history
from intellisports.services import goal_signal_protocol as gsp
from intellisports.services.explore import ORDER, api_season, db_season
from intellisports.services.leagues import CUPS, LEAGUES, LIVE_ONLY_LEAGUES, STUDY_LEAGUES
from intellisports.services.lines import TRAIN_LEAGUES

NOW = datetime(2026, 12, 16, 12, tzinfo=UTC)


def test_every_competition_is_configured_everywhere() -> None:
    codes = {**LEAGUES, **LIVE_ONLY_LEAGUES}
    assert set(codes) == set(api_football.FEED_LEAGUE_IDS) == set(ORDER)
    assert len(set(api_football.FEED_LEAGUE_IDS.values())) == len(codes)
    assert all(len(c) <= 20 for c in codes)  # tamanho da coluna
    assert set(codes) >= CUPS


def test_registered_studies_stay_in_the_original_competitions() -> None:
    assert len(STUDY_LEAGUES) == 11
    assert observation.PRESSURE_V2["competitions"] == sorted(STUDY_LEAGUES)
    assert "SCOTLAND_PREM" not in gsp.STUDY_LEAGUES
    assert "SCOTLAND_PREM" not in TRAIN_LEAGUES


def test_japanese_season_is_shifted() -> None:
    league = LIVE_ONLY_LEAGUES["JAPAN_J1"]
    assert api_season(league) == 2027
    assert live_feed.season_name(league, 2027) == "2026/27" == db_season(league)


@pytest.fixture
def db(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    with session_factory() as session:
        yield session


def _item(fid: int, day: int, home: int, away: int, stats: bool) -> dict[str, Any]:
    kickoff = datetime(2026, 11, 1, 15, tzinfo=UTC) + timedelta(days=day)
    item: dict[str, Any] = {
        "fixture": {
            "id": fid, "date": kickoff.isoformat(), "timestamp": int(kickoff.timestamp()),
            "status": {"short": "AET", "elapsed": 120}, "referee": "W. Collum",
        },
        "league": {"id": 179, "season": 2026, "round": "Regular Season - 1"},
        "teams": {"home": {"id": home, "name": f"T{home}"}, "away": {"id": away, "name": f"T{away}"}},
        "goals": {"home": 3, "away": 1},
        "score": {"halftime": {"home": 1, "away": 0}, "fulltime": {"home": 1, "away": 1}},
    }  # fmt: skip
    if stats:
        item["statistics"] = [
            {"team": {"id": t}, "statistics": [{"type": "Corner Kicks", "value": n}]} for t, n in ((home, 7), (away, 2))
        ]
    return item


class FakeApi:
    def __init__(self) -> None:
        self.paths: list[str] = []

    def get(self, path: str, fresh: bool = False) -> list[dict[str, Any]]:
        self.paths.append(path)
        with_stats = "ids=" in path
        return [_item(1, 0, 247, 257, with_stats), _item(2, 20, 247, 257, with_stats)]  # o confronto se repete


def test_create_season_builds_games_with_the_90_minute_score(db: Session) -> None:
    db.add(Team(country="World", name="Celtic", api_football_id=247))  # visto antes só em copa
    db.commit()
    api: Any = FakeApi()
    assert history.create_season(db, api, "SCOTLAND_PREM", 2026, fresh=True) == (2, 2, 0)
    games = list(db.scalars(select(Match).order_by(Match.kickoff_utc)))
    assert [m.season for m in games] == ["2026/27", "2026/27#2"]
    first = games[0]
    assert (first.home_goals, first.away_goals, first.home_goals_ht, first.home_corners) == (1, 1, 1, 7)
    assert first.status == "finished" and first.referee
    celtic = db.scalars(select(Team).where(Team.api_football_id == 247)).one()
    assert celtic.country == "Scotland"  # o mesmo time, agora com o país
    # Rodar de novo não duplica nem pede estatísticas outra vez.
    api.paths.clear()
    assert history.create_season(db, api, "SCOTLAND_PREM", 2026, fresh=True) == (0, 0, 0)
    assert len(api.paths) == 1


def test_early_odds_pace(db: Session) -> None:
    def game(league: str, hours: int) -> Match:
        return Match(league=league, kickoff_utc=NOW + timedelta(hours=hours))

    assert live_feed.early_refresh(game("EPL", 40), NOW) == live_feed.EARLY_REFRESH
    assert live_feed.early_refresh(game("SCOTLAND_PREM", 40), NOW) == timedelta(hours=12)
    assert live_feed.early_refresh(game("SCOTLAND_PREM", 5), NOW) == live_feed.EARLY_REFRESH


def test_similar_name_with_another_code_is_another_club(db: Session) -> None:
    league = LIVE_ONLY_LEAGUES["ARGENTINA_LP"]
    db.add(Team(country="Argentina", name="Gimnasia L.P.", api_football_id=434))
    db.commit()
    mendoza = live_feed.resolve_team(db, league, "Gimnasia M.", 1066)
    assert db.scalars(select(Team).where(Team.api_football_id == 434)).one().id != mendoza
    assert live_feed.resolve_team(db, league, "Gimnasia L.P.", 1067) not in (mendoza, 1)  # homônimo exato
