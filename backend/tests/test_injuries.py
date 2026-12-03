"""Desfalques (API-Football /injuries, 20 jogos por consulta), titular habitual fora e a visão da rodada em Notícias."""

from datetime import UTC, datetime, timedelta

from cryptography.fernet import Fernet

from intellisports.config import Settings
from intellisports.models import Injury, Match, NewsItem, NewsNote, PlayerMatchStat, PrematchOdds, Team, User
from intellisports.services import injuries
from intellisports.services.http import HttpResponse

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)


def _item(fixture, player_id, name, team, kind="Missing Fixture", reason="Knee Injury"):
    return {"player": {"id": player_id, "name": name, "type": kind, "reason": reason},
            "team": {"id": team}, "fixture": {"id": fixture}}  # fmt: skip


def _world(db):
    user = User(email="n@exemplo.com", password_hash="x", adult_confirmed_at=NOW)
    home = Team(country="England", name="Chelsea", api_football_id=49)
    away = Team(country="England", name="Liverpool", api_football_id=40)
    db.add_all([user, home, away])
    db.flush()
    m = Match(league="EPL", season="2026/27", kickoff_utc=NOW + timedelta(days=1), home_team_id=home.id,
              away_team_id=away.id, status="scheduled", source="test", api_football_id=900)  # fmt: skip
    db.add(m)
    db.flush()
    return user, home, away, m


def test_parse_and_reason_in_portuguese():
    rows = injuries.parse([_item(900, 1, "R. James", 49), _item(900, 2, "M. Salah", 40, "Questionable", "Red Card")])
    assert rows[900][0]["status"] == "out" and rows[900][1]["status"] == "doubtful"
    assert injuries.reason_pt("Knee Injury") == "lesão no joelho" and injuries.reason_pt("Red Card").startswith(
        "suspenso"
    )
    assert injuries.reason_pt("Something New") == "Something New"


def test_run_replaces_the_list_of_each_game(session_factory):
    settings = Settings(_env_file=None, database_url="sqlite://", jwt_secret="j" * 40,
                        credentials_encryption_key=Fernet.generate_key().decode(),
                        api_football_api_key="k" * 32)  # fmt: skip
    calls: list[str] = []
    body = [_item(900, 1, "R. James", 49), _item(900, 2, "M. Salah", 40)]

    def fetch(url, headers=None, **_):
        calls.append(url)
        return HttpResponse(200, {"errors": [], "response": body}, {"x-ratelimit-requests-remaining": "7000"})

    with session_factory() as db:
        _world(db)
        db.commit()
        assert injuries.run(db, settings, NOW, fetch).startswith("1 requisições, 2 desfalques")
        assert "/injuries?ids=900" in calls[0]
        body[:] = [_item(900, 1, "R. James", 49)]  # Salah voltou
        injuries.run(db, settings, NOW, fetch)
        assert [r.name for r in db.query(Injury).all()] == ["R. James"]


def test_habitual_out_and_match_view(session_factory):
    with session_factory() as db:
        user, home, away, m = _world(db)
        games = []
        for i in range(5):
            other = Team(country="England", name=f"O{i}", api_football_id=500 + i)
            db.add(other)
            db.flush()
            g = Match(league="EPL", season="2026/27", kickoff_utc=NOW - timedelta(days=7 * (i + 1)),
                      home_team_id=home.id, away_team_id=other.id, status="finished", source="test",
                      home_goals=1, away_goals=0)  # fmt: skip
            db.add(g)
            db.flush()
            games.append(g)
            for pid in (10, 11):  # 10 sempre titular; 11 titular em 2 de 5
                db.add(PlayerMatchStat(match_id=g.id, player_id=pid, kickoff=g.kickoff_utc, league="EPL",
                                       side="home", team_api_id=49, name=f"P{pid}", starter=pid == 10 or i < 2,
                                       minutes=90))  # fmt: skip
        assert injuries.habitual_out(db, m, 49) is None  # escalação ainda não saiu
        db.add(PrematchOdds(match_id=m.id, source="api_football_lineup", captured_at=NOW, books=0,
                            prices={"lineup": {"home": [11, *range(100, 110)],
                                               "away": list(range(200, 211))}}))  # fmt: skip
        db.add(Injury(match_id=m.id, player_id=1, team_api_id=49, name="R. James", status="out",
                      reason="Knee Injury", fetched_at=NOW))  # fmt: skip
        item = NewsItem(source="manual", league="EPL", link="manual:1", title="nota", summary="", published_at=NOW,
                        fetched_at=NOW, analyzed_at=NOW)  # fmt: skip
        db.add(item)
        db.flush()
        db.add(NewsNote(user_id=user.id, league="EPL", item_id=item.id, team_id=home.id, match_id=m.id, kind="other",
                        status="unknown", summary="treinou separado", created_at=NOW, model="manual"))  # fmt: skip
        db.commit()
        out = injuries.habitual_out(db, m, 49)
        assert [p["player_id"] for p in out] == [10] and out[0]["starts"] == 5
        view = injuries.match_view(db, user.id, m)
        assert view["lineup"] and view["home"]["injuries"][0]["reason"] == "lesão no joelho"
        assert view["home"]["notes"][0]["source"] == "usuário" and view["away"]["injuries"] == []
        assert "R. James (Chelsea, fora, lesão no joelho)" in injuries.known_line(db, m)
        board = injuries.board(db, user.id, NOW)
        row = board["games"][0]
        assert row["out"] == {"home": 1, "away": 0} and row["notes"] == 1 and row["lineup"]
