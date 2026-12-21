"""Pré-registro a favor dos populares: classificação dos jogos, 2026/27 só antes do registro e com fechamento da
OddsPapi, avaliação com mínimo de 500 e uma execução só."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.evaluation import trials
from intellisports.models import Match, OddsQuote, Team, User
from intellisports.services import popular_protocol as study

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
PIN = {"home": 1.60, "draw": 4.20, "away": 5.50}


def test_classify_splits_popular_control_and_skips_two_popular():
    games = [
        ("EPL", "Liverpool", "Burnley", 2, 0, PIN, "x"),
        ("EPL", "Burnley", "Arsenal", 1, 1, PIN, "x"),
        ("EPL", "Arsenal", "Chelsea", 1, 0, PIN, "x"),  # dois populares: fora
        ("EPL", "Fulham", "Burnley", 0, 1, PIN, "x"),  # nenhum: controle (favorito pela Pinnacle)
        ("EPL", "Liverpool", "Fulham", 1, 0, {"home": 1.5}, "x"),  # sem preço completo: fora
    ]
    entries, control = study.classify(games)
    assert [(e["side"], e["won"]) for e in entries] == [("home", True), ("away", False)]
    assert 0.59 < entries[0]["prob"] < 0.61 and entries[0]["odd"] == 1.60
    assert [(c["side"], c["won"]) for c in control] == [("home", False)]


def test_evaluate_needs_500_excess_and_profit():
    rows = [{"prob": 0.6, "odd": 1.62, "won": i % 10 < 7, "part": "a", "league": "EPL"} for i in range(500)]
    assert study.evaluate(rows, [])["verdict"] == "approved"
    cheap = [{**r, "odd": 1.30} for r in rows]  # acerta, mas a odd não paga
    assert study.evaluate(cheap, [])["verdict"] == "rejected"
    assert study.evaluate(rows[:499], [])["verdict"] == "inconclusive"


def _user(db):
    user = User(email="populares@example.com", password_hash="x", adult_confirmed_at=NOW)
    db.add(user)
    db.commit()
    return user


def _recent(db, home, away, kickoff, goals=(2, 0)):
    teams = []
    for name in (home, away):
        team = db.query(Team).filter_by(name=name).first() or Team(country="England", name=name)
        db.add(team)
        db.flush()
        teams.append(team)
    m = Match(league="EPL", season="2026/27", kickoff_utc=kickoff, home_team_id=teams[0].id, away_team_id=teams[1].id,
              status="finished", home_goals=goals[0], away_goals=goals[1], source="football_data_org")  # fmt: skip
    db.add(m)
    db.flush()
    for side, price in PIN.items():
        db.add(OddsQuote(match_id=m.id, source="oddspapi", bookmaker="pinnacle", market="1x2", line=0.0,
                         selection=side, phase="closing", price=price, kickoff_utc=kickoff))  # fmt: skip
    return m


def test_register_runs_once_with_recent_games_before_registration(session_factory, monkeypatch):
    monkeypatch.setattr(study, "_old_games", lambda: iter([("EPL", "Man City", "Burnley", 3, 0, PIN, "2012-2016")]))
    with session_factory() as db:
        user = _user(db)
        _recent(db, "Liverpool", "Burnley", NOW - timedelta(days=3))
        _recent(db, "Fulham", "Arsenal", NOW + timedelta(days=3))  # depois do registro: fora
        db.commit()
        before = trials.trial_count(db, user.id)
        reg = study.register_and_run(db, user, NOW)
        assert trials.trial_count(db, user.id) == before + 1
        assert reg.finished_at is not None
        final = reg.result["final"]
        assert final["popular"]["n"] == 2 and final["verdict"] == "inconclusive"
        assert set(final["by_part"]) == {"2012-2016", "2026/27"}
        with pytest.raises(study.ObservationError):
            study.register_and_run(db, user, NOW)


def test_missing_file_stops_before_saving(session_factory, monkeypatch, tmp_path):
    monkeypatch.setattr(study, "RAW_DIR", tmp_path)
    with session_factory() as db:
        user = _user(db)
        with pytest.raises(study.MissingFileError):
            study.register_and_run(db, user, NOW)
        assert study.registration(db, user.id) is None
