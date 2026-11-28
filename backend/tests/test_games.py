"""Jogos de hoje e entradas de agora: dia de futebol (06:00–05:59 de Brasília), ordem única (ao vivo pelo minuto,
próximos pelo apito, encerrados por último), situação pela foto do ao vivo, tipo/momento/família em cada entrada."""

import uuid
from datetime import UTC, datetime, timedelta

from intellisports.models import LiveSnapshot, Match, PreliveJournalEntry, Team
from intellisports.services import games

NOW = datetime(2026, 11, 28, 20, 0, tzinfo=UTC)  # 17:00 em Brasília


def test_football_day_keeps_the_late_night_games():
    start, end = games.football_day(NOW)
    assert start == datetime(2026, 11, 28, 9, 0, tzinfo=UTC) and end - start == timedelta(days=1)
    early = datetime(2026, 11, 29, 7, 0, tzinfo=UTC)  # 04:00 em Brasília: ainda é o dia 28
    assert games.football_day(early)[0] == start


def _match(db, n, kickoff, status="scheduled"):
    home, away = Team(country="England", name=f"H{n}"), Team(country="England", name=f"A{n}")
    db.add_all([home, away])
    db.flush()
    m = Match(
        league="EPL", season="2026/27", kickoff_utc=kickoff, home_team_id=home.id, away_team_id=away.id,
        status=status, source="football_data_org",
    )  # fmt: skip
    db.add(m)
    db.flush()
    return m


def test_today_orders_live_then_next_then_finished_and_attaches_entries(session_factory):
    with session_factory() as db:
        later = _match(db, 1, NOW + timedelta(hours=2))
        sooner = _match(db, 2, NOW + timedelta(hours=1))
        live = _match(db, 3, NOW - timedelta(minutes=50))
        done = _match(db, 4, NOW - timedelta(hours=4))
        tomorrow = _match(db, 5, NOW + timedelta(hours=20))  # fora do dia de futebol
        db.add(LiveSnapshot(source="api_football", match_id=live.id, captured_at=NOW, status="2H", minute=52,
                            extra=None, home_goals=1, away_goals=0, stats={}))  # fmt: skip
        db.add(LiveSnapshot(source="api_football", match_id=done.id, captured_at=NOW - timedelta(hours=2),
                            status="FT", minute=90, extra=None, home_goals=2, away_goals=2, stats={}))  # fmt: skip
        db.add(PreliveJournalEntry(
            match_id=sooner.id, market="corners_ah", line=-1.0, side="home", selection_label="Mandante -1", odd=1.9,
            book="pinnacle", model=0.6, market_prob=0.52, edge=0.08, kickoff=sooner.kickoff_utc, decided_at=NOW,
        ))  # fmt: skip
        db.commit()
        view = games.today(db, uuid.uuid4(), NOW)
        order = [g["match_id"] for g in view["games"]]
        assert order == [live.id, sooner.id, later.id, done.id] and tomorrow.id not in order
        first = view["games"][0]
        assert first["status"] == "live" and first["minute"] == 52 and first["home_goals"] == 1
        assert view["games"][3]["status"] == "finished"  # pela foto final, antes do calendário
        (entry,) = view["games"][1]["entries"]
        assert entry["kind"] == "journal" and entry["moment"] == "pre" and entry["family"] == "escanteios"
        now = games.now_view(db, uuid.uuid4(), NOW)
        assert [g["match_id"] for g in now["games"]] == [sooner.id]  # só jogos com entradas
        assert now["counts"]["pre_waiting"] == 1
