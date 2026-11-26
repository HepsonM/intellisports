"""Pré-registro da pressão contra a odd ao vivo: regra válida, N, cada jogo uma vez, resultado escondido e congelado."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.evaluation.trials import trial_count
from intellisports.models import Match, Team, User
from intellisports.services import alerts, replay
from intellisports.services import pressure_odds_protocol as pop
from intellisports.services.observation import ObservationError

NOW = datetime(2026, 11, 26, 21, 0, tzinfo=UTC)


def test_frozen_rule_is_a_valid_rule():
    config = alerts.RuleConfig.model_validate(pop.RULE)
    assert config.target == "next_goal_side" and config.cooldown_minutes >= config.minute_to - config.minute_from


def test_evaluate_verdicts():
    good = [{"profit": 1.5, "fair": 0.4} for _ in range(150)] + [{"profit": -1.0, "fair": 0.4} for _ in range(150)]
    assert pop.evaluate(good, complete=True)["verdict"] == "approved"
    bad = [{"profit": 0.8, "fair": 0.45} for _ in range(140)] + [{"profit": -1.0, "fair": 0.45} for _ in range(160)]
    result = pop.evaluate(bad, complete=True)
    assert result["verdict"] == "rejected" and result["hit_rate"] == pytest.approx(140 / 300, abs=0.001)
    assert pop.evaluate(good, complete=False)["verdict"] == "inconclusive"


def test_section_processes_each_game_once_hides_and_freezes(session_factory, monkeypatch):
    with session_factory() as db:
        user = User(email="p@exemplo.com", password_hash="x", adult_confirmed_at=NOW)
        home, away = Team(country="England", name="A"), Team(country="England", name="B")
        db.add_all([user, home, away])
        db.commit()
        before = trial_count(db, user.id)
        pop.register(db, user, NOW)
        assert trial_count(db, user.id) == before + 1
        with pytest.raises(ObservationError):
            pop.register(db, user, NOW)

        matches: list[Match] = []
        replayed: list[int] = []

        def add_games(n):
            for _ in range(n):
                i = len(matches)
                m = Match(
                    league="EPL", season=f"{2000 + i}", kickoff_utc=NOW + timedelta(hours=i + 1),
                    home_team_id=home.id, away_team_id=away.id, status="finished", source="api_football",
                )  # fmt: skip
                db.add(m)
                db.flush()
                matches.append(m)

        def fake_replay(db, config, match, steps, result):
            replayed.append(match.id)
            result.entries.append({"match_id": match.id, "minute": 30, "odd": 3.0, "fair": 0.3, "profit": 2.0})

        monkeypatch.setattr(replay, "finished_matches", lambda db, since, until, leagues=None: list(matches))
        monkeypatch.setattr(replay, "load_steps", lambda db, match: [])
        monkeypatch.setattr(replay, "replay_steps", fake_replay)

        add_games(100)
        view = pop.section(db, user.id, NOW)
        assert view["collected"] == 100 and view["result"] is None
        pop.section(db, user.id, NOW)
        assert len(replayed) == 100  # jogos já processados não rodam de novo

        add_games(200)
        view = pop.section(db, user.id, NOW)
        assert view["ready"] and view["result"]["entries"] == 300
        frozen = view["result"]
        add_games(5)
        assert pop.section(db, user.id, NOW)["result"] == frozen
