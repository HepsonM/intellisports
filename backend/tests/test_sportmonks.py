"""Ao vivo pela Sportmonks (grátis): leitura do jogo, soma dos jogadores, pareamento, coleta e separação das fontes."""

from datetime import UTC, datetime, timedelta

import pytest
from cryptography.fernet import Fernet

from intellisports.config import Settings
from intellisports.models import LivePlayer, LiveSnapshot, LiveTrack, Match, Notification, Team, User
from intellisports.services import live, observation, sportmonks
from intellisports.services.http import HttpResponse

KICKOFF = datetime(2026, 11, 28, 15, 0, tzinfo=UTC)


def detail(name, value):
    return {"type": {"developer_name": name}, "data": {"value": value}}


def fixture(state="INPLAY_2ND_HALF", minute=67, home_goals=1, events=None):
    return {
        "id": 777,
        "league_id": 8,
        "starting_at_timestamp": int(KICKOFF.timestamp()),
        "participants": [
            {"id": 1, "name": "Arsenal", "meta": {"location": "home"}},
            {"id": 2, "name": "Chelsea", "meta": {"location": "away"}},
        ],
        "scores": [
            {"description": "1ST_HALF", "score": {"goals": 1, "participant": "home"}},
            {"description": "CURRENT", "score": {"goals": home_goals, "participant": "home"}},
            {"description": "CURRENT", "score": {"goals": 0, "participant": "away"}},
        ],
        "state": {"developer_name": state},
        "periods": [{"minutes": 45, "ticking": False}, {"minutes": minute, "ticking": True}],
        "statistics": [
            {"participant_id": 1, **detail("CORNERS", 6)},
            {"participant_id": 2, **detail("CORNERS", 2)},
            {"participant_id": 1, **detail("BALL_POSSESSION", 61)},
        ],
        "events": events
        if events is not None
        else [
            {"type": {"developer_name": "GOAL"}, "minute": 30, "participant_id": 1, "player_name": "Saka"},
            {"type": {"developer_name": "YELLOWREDCARD"}, "minute": 55, "participant_id": 2, "player_name": "X"},
        ],
        "lineups": [
            {
                "player_id": 10,
                "team_id": 1,
                "player_name": "Saka",
                "jersey_number": 7,
                "type_id": 11,
                "details": [detail("SHOTS_TOTAL", 4), detail("SHOTS_ON_TARGET", 2), detail("CAPTAIN", True)],
            },
            {
                "player_id": 11,
                "team_id": 1,
                "player_name": "Odegaard",
                "jersey_number": 8,
                "type_id": 11,
                "details": [detail("SHOTS_TOTAL", 1), detail("KEY_PASSES", 3)],
            },
            {
                "player_id": 20,
                "team_id": 2,
                "player_name": "Palmer",
                "jersey_number": 10,
                "type_id": 12,
                "details": [detail("SHOTS_TOTAL", 2)],
            },
        ],
    }


def test_parse_sums_players_and_maps_events():
    fx = sportmonks.parse_fixture(fixture())
    s = fx.state
    assert (s.status, s.minute, s.home_goals, s.away_goals) == ("2H", 67, 1, 0)
    assert s.stats["home"]["shots"] == 5 and s.stats["home"]["shots_on"] == 2 and s.stats["home"]["key_passes"] == 3
    assert s.stats["home"]["corners"] == 6 and s.stats["home"]["possession"] == 61
    assert s.stats["away"]["shots"] == 2 and s.stats["away"]["red"] == 1
    assert "xg" not in s.stats["home"]  # o plano grátis não tem xG: nunca inventar zero
    assert [(e.type, e.detail, e.side) for e in s.events] == [
        ("Goal", "Normal Goal", "home"),
        ("Card", "Second Yellow / Red Card", "away"),
    ]
    saka = next(p for p in fx.players if p.name == "Saka")
    assert saka.starter and saka.stats == {"shots_total": 4.0, "shots_on_target": 2.0}  # booleano fica de fora
    assert not next(p for p in fx.players if p.name == "Palmer").starter


@pytest.fixture
def world(session_factory):
    settings = Settings(
        _env_file=None,
        database_url="sqlite://",
        jwt_secret="j" * 40,
        credentials_encryption_key=Fernet.generate_key().decode(),
        sportmonks_api_token="t" * 60,
    )
    sportmonks._last_poll.clear()
    with session_factory() as db:
        user = User(email="s@exemplo.com", password_hash="x", adult_confirmed_at=KICKOFF)
        home, away = Team(country="England", name="Arsenal"), Team(country="England", name="Chelsea")
        db.add_all([user, home, away])
        db.flush()
        match = Match(
            league="EPL",
            season="2026/27",
            kickoff_utc=KICKOFF,
            home_team_id=home.id,
            away_team_id=away.id,
            status="scheduled",
            source="football_data_org",
        )
        db.add(match)
        db.commit()
        return session_factory, settings, user.id, match.id


class FakeApi:
    def __init__(self):
        self.calls = []
        self.body = fixture()

    def __call__(self, url, headers=None, **_):
        self.calls.append((url, headers))
        return HttpResponse(200, {"data": [self.body], "rate_limit": {"remaining": 150}}, {})


def test_poll_links_stores_and_finishes_once(world):
    factory, settings, user_id, match_id = world
    api = FakeApi()
    with factory() as db:
        now = KICKOFF + timedelta(minutes=70)
        assert sportmonks.poll_due(db, settings, now, api) == 1
        url, headers = api.calls[0]
        assert "t" * 60 not in url and headers == {"Authorization": "t" * 60}
        assert "fixtureLeagues:8,82" in url
        match = db.get(Match, match_id)
        assert match.sportmonks_id == 777 and match.status == "live" and match.home_goals == 1
        snap = db.query(LiveSnapshot).one()
        assert snap.source == "sportmonks" and snap.stats["home"]["shots"] == 5
        assert db.query(LivePlayer).count() == 3
        track = db.query(LiveTrack).one()
        assert track.source == "sportmonks" and track.status == "active"
        # Não ocupa a vaga da API-Football nem entra no teste da pressão v1.
        assert live.active_tracks(db, user_id) == []
        assert sportmonks.poll_due(db, settings, now + timedelta(seconds=30), api) == 0  # ainda não venceu o minuto
        api.body = fixture(state="FT", minute=90)
        assert sportmonks.poll_due(db, settings, now + timedelta(minutes=30), api) == 1
        assert track.status == "finished" and db.get(Match, match_id).status == "finished"
        notes = db.query(Notification).filter(Notification.title.like("Jogo encerrado%")).count()
        calls = len(api.calls)
        # Jogo encerrado e nenhum outro na janela: nem consulta a fonte.
        assert sportmonks.poll_due(db, settings, now + timedelta(minutes=31), api) == 0 and len(api.calls) == calls
        # Com outro jogo na janela, o encerrado continua na lista da fonte por 15 min, mas nada novo é gravado.
        other = Match(
            league="BUNDESLIGA",
            season="2026/27",
            kickoff_utc=now + timedelta(minutes=40),
            home_team_id=match.home_team_id,
            away_team_id=match.away_team_id,
            status="scheduled",
            source="x",
        )
        db.add(other)
        db.commit()
        assert sportmonks.poll_due(db, settings, now + timedelta(minutes=32), api) == 0
        assert len(api.calls) == calls + 1 and db.query(LiveSnapshot).count() == 2
        assert db.query(Notification).filter(Notification.title.like("Jogo encerrado%")).count() == notes == 1


def test_no_call_without_games_in_the_window(world):
    factory, settings, _, _ = world
    api = FakeApi()
    with factory() as db:
        assert sportmonks.poll_due(db, settings, KICKOFF - timedelta(hours=2), api) == 0
        assert api.calls == []


def test_rate_reserve_stops_calls(world):
    factory, settings, _, _ = world
    api = FakeApi()
    with factory() as db:
        from intellisports.models import SourceQuota

        now = KICKOFF + timedelta(minutes=10)
        db.add(SourceQuota(source="sportmonks", remaining=sportmonks.RATE_RESERVE, updated_at=now))
        db.commit()
        assert sportmonks.poll_due(db, settings, now, api) == 0 and api.calls == []


def test_pressure_v1_ignores_sportmonks_snapshots(world):
    factory, settings, user_id, match_id = world
    api = FakeApi()
    with factory() as db:
        obs = observation.start(db, db.get(User, user_id), KICKOFF - timedelta(days=1))
        api.body = fixture(state="FT", minute=90)
        sportmonks.poll_due(db, settings, KICKOFF + timedelta(minutes=100), api)
        games, goals = observation.pressure_sample(db, user_id, obs.started_at)
        assert games == 0 and goals == []
        sm_games, _ = observation.pressure_sample(db, user_id, obs.started_at, live.SPORTMONKS_SOURCE)
        assert sm_games == 1


def test_match_view_uses_one_source(client, auth_headers, world):
    factory, settings, _, match_id = world
    with factory() as db:
        sportmonks.poll_due(db, settings, KICKOFF + timedelta(minutes=70), FakeApi())
    body = client.get(f"/api/live/matches/{match_id}", headers=auth_headers).json()
    assert body["source"] == "sportmonks" and body["sources"] == ["sportmonks"]
    keys = {s["key"] for s in body["stats"]}
    assert "xg" not in keys and "shots_in_box" not in keys and {"shots", "shots_on", "key_passes"} <= keys
    assert {p["name"] for p in body["players"]} == {"Saka", "Odegaard", "Palmer"}
    missing = client.get(f"/api/live/matches/{match_id}?source=api_football", headers=auth_headers)
    assert missing.status_code == 404
