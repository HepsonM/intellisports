"""Laboratório adaptativo: grade de variações, espera por dados, treino só no passado, validação só em jogos novos,
veredito com correção pelos candidatos, promoção e contagem no N."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.evaluation.trials import trial_count
from intellisports.models import AlertRule, LabCycle, LiveEvent, LiveOdds, LiveSnapshot, Match, Team, User
from intellisports.services import alerts, lab

T0 = datetime(2026, 11, 26, 12, 0, tzinfo=UTC)
BASE = {
    "pressure_side": "home",
    "pressure_min": 50,
    "pressure_minutes": 3,
    "min_shots_on_10": 2,
    "target": "next_goal_side",
    "cooldown_minutes": 90,
}


def add_game(db, n, kickoff, scorer="home"):
    """Jogo encerrado: o mandante pressiona do 50 ao 70 e `scorer` marca aos 72."""
    home, away = Team(country="World", name=f"C{n}"), Team(country="World", name=f"F{n}")
    db.add_all([home, away])
    db.flush()
    match = Match(
        league="UCL",
        season="2026/27",
        kickoff_utc=kickoff,
        home_team_id=home.id,
        away_team_id=away.id,
        status="finished",
        source="api_football",
        home_goals=1 if scorer == "home" else 0,
        away_goals=1 if scorer == "away" else 0,
    )
    db.add(match)
    db.flush()
    shots = 0
    for minute in range(46, 91):
        if 50 <= minute <= 70:
            shots += 1
        at = kickoff + timedelta(minutes=minute + 15)
        db.add(
            LiveSnapshot(
                source="api_football",
                match_id=match.id,
                captured_at=at,
                status="FT" if minute == 90 else "2H",
                minute=minute,
                extra=None,
                home_goals=0,
                away_goals=0,
                stats={"home": {"shots_on": shots, "shots": shots}, "away": {"shots_on": 0, "shots": 0}},
            )
        )
        db.add(
            LiveOdds(
                match_id=match.id,
                captured_at=at,
                minute=minute,
                home_goals=0,
                away_goals=0,
                blocked=False,
                markets={"next_goal": {"n": 1, "home": 2.2, "none": 2.4, "away": 6.0}},
            )
        )
    db.add(
        LiveEvent(
            source="api_football",
            match_id=match.id,
            minute=72,
            extra=0,
            side=scorer,
            type="Goal",
            detail="Normal Goal",
            player="X",
            seen_at=kickoff + timedelta(minutes=88),
        )
    )


@pytest.fixture
def world(session_factory, monkeypatch):
    monkeypatch.setattr(lab, "LAB_DATA_START", T0 - timedelta(days=30))
    monkeypatch.setattr(lab, "NEW_CYCLES_PAUSED_UNTIL", T0 - timedelta(days=1))  # pausa já passou nestes testes
    for key, value in (("min_training_games", 3), ("min_training_entries", 2), ("validation_entries", 3)):
        monkeypatch.setitem(lab.PROTOCOL, key, value)
    with session_factory() as db:
        user = User(email="lab@exemplo.com", password_hash="x", adult_confirmed_at=T0)
        db.add(user)
        db.flush()
        db.add(AlertRule(user_id=user.id, created_at=T0, name="Base", hypothesis="h" * 12, config=BASE, active=True))
        db.commit()
        return session_factory, user.id


def test_variation_grid_includes_base_and_respects_limits():
    base = alerts.RuleConfig.model_validate(BASE)
    grid = lab.variations(base)
    assert len(grid) == 9 and base in grid
    assert {g.pressure_min for g in grid} == {40, 50, 60} and {g.min_shots_on_10 for g in grid} == {1, 2, 3}
    no_pressure = alerts.RuleConfig.model_validate({"pressure_side": "none", "target": "corners_over_main"})
    assert len(lab.variations(no_pressure)) == 2  # sem pressão, só o sinal varia (0 não desce de zero)


def test_waits_for_enough_games(world):
    factory, user_id = world
    with factory() as db:
        add_game(db, 1, T0 - timedelta(days=2))
        db.commit()
        assert "aguardando dados: 1 de 3" in lab.run(db, T0)
        assert db.query(LabCycle).count() == 0


def test_pause_blocks_new_cycles_but_not_the_running_validation(world, monkeypatch):
    factory, user_id = world
    with factory() as db:
        for i in range(3):
            add_game(db, i, T0 - timedelta(days=3 - i))
        db.commit()
        monkeypatch.setattr(lab, "NEW_CYCLES_PAUSED_UNTIL", T0 + timedelta(days=30))
        before = trial_count(db, user_id)
        assert "pausa" in lab.run(db, T0)
        assert db.query(LabCycle).count() == 0 and trial_count(db, user_id) == before  # nada novo no N

        # Um ciclo aberto antes da pausa segue validando e encerra normalmente.
        monkeypatch.setattr(lab, "NEW_CYCLES_PAUSED_UNTIL", T0 - timedelta(days=1))
        lab.run(db, T0)
        monkeypatch.setattr(lab, "NEW_CYCLES_PAUSED_UNTIL", T0 + timedelta(days=30))
        for i in range(3):
            add_game(db, 10 + i, T0 + timedelta(days=1 + i))
        db.commit()
        assert "encerrado" in lab.run(db, T0 + timedelta(days=5))
        assert "pausa" in lab.run(db, T0 + timedelta(days=6))  # e o próximo não começa
        assert db.query(LabCycle).count() == 1


def test_full_cycle_trains_on_past_validates_on_new_games_and_counts_in_n(world, monkeypatch):
    factory, user_id = world
    with factory() as db:
        for i in range(3):
            add_game(db, i, T0 - timedelta(days=3 - i))
        db.commit()
        before = trial_count(db, user_id)
        assert "ciclo" in lab.run(db, T0)
        cycle = db.query(LabCycle).one()
        assert cycle.status == "validating" and cycle.train_games == 3 and cycle.variations == 9
        assert cycle.new_trials == 8 and trial_count(db, user_id) == before + 8  # a base já era regra
        assert len(cycle.candidates) == 3 and all(c["training"]["settled"] == 3 for c in cycle.candidates)
        assert cycle.protocol_hash == lab.protocol_hash(lab.PROTOCOL)

        # Jogos antigos não entram na validação: sem jogos novos, nada decidido.
        lab.run(db, T0 + timedelta(hours=1))
        assert all(not c["done"] for c in cycle.result["candidates"])

        for i in range(3):
            add_game(db, 10 + i, T0 + timedelta(days=1 + i), scorer="home" if i < 2 else "away")
        db.commit()
        lab.run(db, T0 + timedelta(days=5))
        assert cycle.status == "finished"
        rows = cycle.result["candidates"]
        assert all(r["validation"]["settled"] == 3 for r in rows)
        assert all(r["verdict"] == "rejected" for r in rows)  # 2 ganhos e 1 perda: longe de p < 0,05 / 3
        assert db.query(AlertRule).count() == 1  # nada promovido


def test_approved_candidate_is_promoted_without_double_counting_n(world, monkeypatch):
    factory, user_id = world
    with factory() as db:
        for i in range(3):
            add_game(db, i, T0 - timedelta(days=3 - i))
        db.commit()
        lab.run(db, T0)
        for i in range(3):
            add_game(db, 10 + i, T0 + timedelta(days=1 + i))
        db.commit()
        monkeypatch.setattr(lab, "_p_value", lambda profits: 0.001)
        n_before = trial_count(db, user_id)
        assert "promovida" in lab.run(db, T0 + timedelta(days=5))
        promoted = db.query(AlertRule).filter(AlertRule.name.like("Lab · %")).all()
        assert len(promoted) == 3 and all(r.active for r in promoted)
        # A variação promovida já contava como exploração; virar regra não soma de novo.
        assert trial_count(db, user_id) == n_before
