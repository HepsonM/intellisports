"""Saúde da coleta e prazos dos estudos: falhas seguidas avisam uma vez, problemas são detectados e a previsão segue o
ritmo recente."""

from datetime import UTC, date, datetime, timedelta

from intellisports.models import (
    JobRun,
    LiveSnapshot,
    Match,
    Notification,
    SourceQuota,
    StudyProgress,
    Team,
    User,
)
from intellisports.services import collection, health

NOW = datetime(2026, 11, 30, 18, 0, tzinfo=UTC)


def _user(db):
    db.add(User(email="h@exemplo.com", password_hash="x", adult_confirmed_at=NOW))
    db.commit()


def test_second_consecutive_failure_alerts_once_and_success_resets(session_factory):
    with session_factory() as db:
        _user(db)
        collection.record(db, "calendar", NOW, False, "falha da fonte: timeout")
        assert db.query(Notification).count() == 0
        collection.record(db, "calendar", NOW + timedelta(hours=1), False, "falha da fonte: timeout")
        assert db.get(JobRun, "calendar").failures == 2
        assert [n.kind for n in db.query(Notification)] == ["health"]
        collection.record(db, "calendar", NOW + timedelta(hours=2), False, "falha da fonte: timeout")
        assert db.query(Notification).count() == 1  # a 3ª falha não repete o aviso
        assert any(p["key"] == "job:calendar" for p in health.check(db, NOW + timedelta(hours=2)))
        collection.record(db, "calendar", NOW + timedelta(hours=3), True, "ok")
        assert db.get(JobRun, "calendar").failures == 0


def test_detects_stopped_collector_stalled_game_and_low_quota(session_factory):
    with session_factory() as db:
        _user(db)
        db.add(JobRun(name="health", last_run_at=NOW - timedelta(minutes=45), ok=True, detail="", failures=0))
        home, away = Team(country="Brazil", name="Coritiba"), Team(country="Brazil", name="Flamengo")
        db.add_all([home, away])
        db.flush()
        match = Match(league="BRASILEIRAO", season="2026", kickoff_utc=NOW - timedelta(minutes=40),
                      home_team_id=home.id, away_team_id=away.id, status="live", source="api_football")  # fmt: skip
        db.add(match)
        db.flush()
        db.add(LiveSnapshot(match_id=match.id, captured_at=NOW - timedelta(minutes=15), status="1H", minute=24,
                            extra=None, home_goals=0, away_goals=0, stats={}, source="api_football"))  # fmt: skip
        db.add(SourceQuota(source="api_football", remaining=300, limit_day=7500, updated_at=NOW))
        db.commit()
        keys = {p["key"] for p in health.check(db, NOW)}
        assert {"collector", f"live:{match.id}", "quota"} <= keys
        # A tarefa não avisa "coletor parado" (quem avisaria é ele mesmo), mas avisa os outros uma vez a cada 6 h.
        health.run(db, NOW)
        titles = [n.title for n in db.query(Notification)]
        assert not any("Coletor parado" in t for t in titles) and len(titles) == 2
        health.run(db, NOW + timedelta(minutes=10))
        assert db.query(Notification).count() == 2


def test_half_time_is_not_a_stalled_game(session_factory):
    with session_factory() as db:
        home, away = Team(country="Brazil", name="A"), Team(country="Brazil", name="B")
        db.add_all([home, away])
        db.flush()
        match = Match(league="BRASILEIRAO", season="2026", kickoff_utc=NOW - timedelta(minutes=60),
                      home_team_id=home.id, away_team_id=away.id, status="live", source="api_football")  # fmt: skip
        db.add(match)
        db.flush()
        db.add(LiveSnapshot(match_id=match.id, captured_at=NOW - timedelta(minutes=12), status="HT", minute=45,
                            extra=None, home_goals=0, away_goals=0, stats={}, source="api_football"))  # fmt: skip
        db.commit()
        assert health.check(db, NOW) == []


def test_forecast_uses_recent_pace_and_flags_a_missed_deadline(session_factory):
    today = NOW.astimezone(health.BRASILIA).date()
    with session_factory() as db:
        db.add(StudyProgress(key="slow", unit="entradas", day=today - timedelta(days=10), done=0, target=300))
        db.add(StudyProgress(key="fast", unit="entradas", day=today - timedelta(days=10), done=100, target=300))
        db.commit()
        items = [
            {"key": "slow", "unit": "entradas", "done": 10, "target": 300, "deadline": "2027-01-31",
             "registered_at": None},
            {"key": "fast", "unit": "entradas", "done": 200, "target": 300, "deadline": "2027-05-31",
             "registered_at": None},
            {"key": "new", "unit": "entradas", "done": 5, "target": 300, "deadline": None,
             "registered_at": (NOW - timedelta(hours=6)).isoformat()},
        ]  # fmt: skip
        got = {f["key"]: f for f in health.forecast(db, items, NOW)}
        assert got["fast"]["rate_per_day"] == 10.0 and got["fast"]["eta"] == (today + timedelta(days=10)).isoformat()
        assert got["fast"]["late"] is False
        assert got["slow"]["rate_per_day"] == 1.0 and got["slow"]["late"] is True  # 290 dias passa de 31/01
        assert got["new"]["eta"] is None  # menos de 1 dia de registro e sem fotos: sem previsão
        assert health.snapshot(db, items, today) == 3
        assert health.snapshot(db, items, today) == 0  # uma vez por dia
        assert isinstance(today, date)


def test_forecast_of_a_test_phase_counts_from_the_phase_start(session_factory):
    # Escanteio 10' (06/12/2026): 30 jogos de teste em 3 dias de teste, registrado há 10 dias.
    item = {"key": "phased", "unit": "jogos de teste", "done": 30, "target": 300, "deadline": "2027-05-31",
            "registered_at": (NOW - timedelta(days=10)).isoformat(),
            "phase_started_at": (NOW - timedelta(days=3)).isoformat()}  # fmt: skip
    with session_factory() as db:
        got = health.forecast(db, [item], NOW)[0]
    assert got["rate_per_day"] == 10.0 and got["rate_basis"] == "desde o início do teste"
    assert got["late"] is False


def test_forgotten_tracks_are_closed(session_factory):
    from intellisports.models import LiveTrack

    with session_factory() as db:
        _user(db)
        user = db.query(User).first()
        home, away = Team(country="Italy", name="Sassuolo"), Team(country="Italy", name="Napoli")
        other = Team(country="Italy", name="Roma")
        db.add_all([home, away, other])
        db.flush()
        done = Match(league="SERIE_A", season="2026/27", kickoff_utc=NOW - timedelta(days=1), home_team_id=home.id,
                     away_team_id=away.id, status="finished", source="api_football")  # fmt: skip
        silent = Match(league="SERIE_A", season="2026/27", kickoff_utc=NOW - timedelta(hours=5), home_team_id=other.id,
                       away_team_id=away.id, status="live", source="api_football")  # fmt: skip
        fresh = Match(league="SERIE_A", season="2026/27", kickoff_utc=NOW - timedelta(minutes=30),
                      home_team_id=other.id, away_team_id=home.id, status="live", source="api_football")  # fmt: skip
        db.add_all([done, silent, fresh])
        db.flush()
        for m, started in ((done, NOW - timedelta(days=1)), (silent, NOW - timedelta(hours=5)),
                           (fresh, NOW - timedelta(minutes=30))):  # fmt: skip
            db.add(LiveTrack(user_id=user.id, match_id=m.id, started_at=started, status="active"))
        db.add(LiveSnapshot(match_id=fresh.id, captured_at=NOW - timedelta(minutes=1), status="1H", minute=29,
                            extra=None, home_goals=0, away_goals=0, stats={}, source="api_football"))  # fmt: skip
        db.commit()
        assert health.close_stale_tracks(db, NOW) == 2
        status = {t.match_id: t.status for t in db.query(LiveTrack)}
        assert status == {done.id: "finished", silent.id: "error", fresh.id: "active"}


def test_worker_reports_a_collection_gap_on_start(session_factory):
    from intellisports.workers import live as worker

    with session_factory() as db:
        _user(db)
        db.add(JobRun(name="calendar", last_run_at=NOW - timedelta(hours=2, minutes=34), ok=True, detail="",
                      failures=0))  # fmt: skip
        db.commit()
        assert worker.report_gap(db, NOW) is True
        assert "Coleta parada desde" in db.query(Notification).one().title
        assert worker.report_gap(db, NOW + timedelta(minutes=1)) is False  # não repete em 6 h


def test_heartbeat_goes_stale():
    from intellisports.workers.live import Heartbeat

    heart = Heartbeat()
    assert not heart.stale(timedelta(minutes=20))
    heart.at -= 21 * 60
    assert heart.stale(timedelta(minutes=20))
