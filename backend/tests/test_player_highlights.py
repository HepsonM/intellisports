"""Tela inicial de Jogadores: destaques do dia e líderes da amostra a partir da última foto de cada jogo, sem
requisição; líderes só com 180+ minutos."""

from datetime import UTC, datetime, timedelta

from intellisports.models import LiveSnapshot, Match, Team
from intellisports.services import player_highlights as ph

NOW = datetime(2026, 11, 28, 20, 0, tzinfo=UTC)


def test_highlights_from_the_last_snapshot_of_each_game(session_factory):
    with session_factory() as db:
        home, away = Team(country="England", name="Arsenal"), Team(country="England", name="Chelsea")
        db.add_all([home, away])
        db.flush()
        match = Match(
            league="EPL", season="2026/27", kickoff_utc=NOW - timedelta(minutes=60), home_team_id=home.id,
            away_team_id=away.id, status="live", source="football_data_org",
        )  # fmt: skip
        db.add(match)
        db.flush()
        old = {"10": {"side": "home", "name": "Saka", "g": 0, "sho": 1, "min": 30}}
        new = {
            "10": {"side": "home", "name": "Saka", "g": 1, "sho": 2, "sh": 3, "min": 55, "rating": "8.1"},
            "20": {"side": "away", "name": "Palmer", "yc": 1, "fc": 2, "min": 55},
        }
        for minute, players in ((30, old), (55, new)):
            at = NOW - timedelta(minutes=60 - minute)
            db.add(LiveSnapshot(source="api_football", match_id=match.id, captured_at=at, status="2H", minute=minute,
                                extra=None, home_goals=1, away_goals=0, stats={"players": players}))  # fmt: skip
        db.commit()
        h = ph.highlights(db, NOW)
        (game,) = h["live"]
        assert game["players"][0]["name"] == "Saka" and game["players"][0]["goals"] == 1  # a foto mais recente
        assert h["today"]["goals"][0]["team"] == "Arsenal"
        assert h["today"]["cards"][0]["name"] == "Palmer"
        assert h["leaders"]["goals"] == []  # 55 minutos: abaixo do mínimo de 180
