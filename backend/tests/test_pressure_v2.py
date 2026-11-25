"""Pressão v2: registro congelado com hash, soma no N, amostra só com odds pré-jogo e a partir do registro, resultado
escondido até o tamanho fixo e congelado depois."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.evaluation.trials import trial_count
from intellisports.models import LiveEvent, LiveSnapshot, Match, PrematchOdds, Team, User
from intellisports.services import observation

REGISTERED = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
ODDS = {"pinnacle": {"1x2": {"home": 2.4, "draw": 3.4, "away": 3.0}}}


@pytest.fixture
def world(session_factory):
    with session_factory() as db:
        user = User(email="v2@exemplo.com", password_hash="x", adult_confirmed_at=REGISTERED)
        db.add(user)
        db.commit()
        return session_factory, user.id


def add_game(db, n, kickoff, odds=True, league="UCL"):
    home, away = Team(country="World", name=f"Casa {n}"), Team(country="World", name=f"Fora {n}")
    db.add_all([home, away])
    db.flush()
    match = Match(
        league=league,
        season="2026/27",
        kickoff_utc=kickoff,
        home_team_id=home.id,
        away_team_id=away.id,
        status="finished",
        source="api_football",
        api_football_id=5000 + n,
    )
    db.add(match)
    db.flush()
    for i, (minute, shots) in enumerate([(2, 0), (4, 0), (6, 3), (8, 3), (12, 3)]):
        db.add(
            LiveSnapshot(
                source="api_football",
                match_id=match.id,
                captured_at=kickoff + timedelta(minutes=minute + i),
                status="2H" if minute > 45 else "1H",
                minute=minute,
                extra=None,
                home_goals=0 if minute < 10 else 1,
                away_goals=0,
                stats={"home": {"shots_on": shots}, "away": {"shots_on": 0}},
            )
        )
    db.add(
        LiveEvent(
            source="api_football",
            match_id=match.id,
            minute=10,
            extra=0,
            side="home",
            type="Goal",
            detail="Normal Goal",
            player="X",
            seen_at=kickoff + timedelta(minutes=12),
        )
    )
    if odds:
        db.add(
            PrematchOdds(
                match_id=match.id,
                source="api_football",
                captured_at=kickoff - timedelta(minutes=50),
                books=5,
                prices=ODDS,
            )
        )
    db.commit()
    return match


def test_register_once_counts_in_n_and_hides_until_fixed_size(world, monkeypatch):
    factory, user_id = world
    monkeypatch.setitem(observation.PRESSURE_V2, "target_goals", 2)
    with factory() as db:
        user = db.get(User, user_id)
        assert observation.pressure_v2_section(db, user_id, REGISTERED)["registered"] is False
        before = trial_count(db, user_id)
        reg = observation.register_pressure_v2(db, user, REGISTERED)
        assert reg.protocol_hash == observation.protocol_hash(reg.protocol)
        assert trial_count(db, user_id) == before + 1
        with pytest.raises(observation.ObservationError):
            observation.register_pressure_v2(db, user, REGISTERED + timedelta(hours=1))

        add_game(db, 1, REGISTERED - timedelta(hours=3))  # antes do registro: fora
        add_game(db, 2, REGISTERED + timedelta(hours=2), odds=False)  # sem força dos times: fora
        add_game(db, 3, REGISTERED + timedelta(hours=3))
        section = observation.pressure_v2_section(db, user_id, REGISTERED + timedelta(hours=6))
        assert section["games"] == 1 and section["games_without_odds"] == 1 and section["qualified"] == 1
        assert section["ready"] is False and section["result"] is None  # sem espiar

        add_game(db, 4, REGISTERED + timedelta(hours=4))
        done = observation.pressure_v2_section(db, user_id, REGISTERED + timedelta(hours=8))
        assert done["ready"] and done["result"]["qualified"] == 2 and done["verdict"] in ("approved", "rejected")

        add_game(db, 5, REGISTERED + timedelta(hours=9))  # depois do tamanho fixo: não muda nada
        again = observation.pressure_v2_section(db, user_id, REGISTERED + timedelta(days=1))
        assert again["result"] == done["result"] and again["frozen_at"] == done["frozen_at"]


def test_deadline_without_enough_goals_is_inconclusive(world):
    factory, user_id = world
    with factory() as db:
        observation.register_pressure_v2(db, db.get(User, user_id), REGISTERED)
        add_game(db, 1, REGISTERED + timedelta(hours=1))
        section = observation.pressure_v2_section(db, user_id, observation.PRESSURE_V2_DEADLINE)
        assert section["ready"] and section["verdict"] == "inconclusive"


def test_api_registers_v2(client, auth_headers):
    response = client.post("/api/observation/pressure-v2", headers=auth_headers)
    assert response.status_code == 200
    again = client.post("/api/observation/pressure-v2", headers=auth_headers)
    assert again.status_code == 409 and again.json()["detail"]["code"] == "already_registered"
