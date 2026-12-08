"""Replay de regras sobre jogos gravados (sem olhar o futuro, com silêncio e odd do minuto), N e diário."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.evaluation.trials import trial_count
from intellisports.models import AlertEvent, AlertRule, LiveEvent, LiveOdds, LiveSnapshot, Match, Team, User
from intellisports.services import alerts, journal, replay

KICKOFF = datetime(2026, 11, 25, 20, 0, tzinfo=UTC)


@pytest.fixture
def played(session_factory):
    """Um jogo encerrado 1 × 0: o mandante pressiona do 50 ao 70 e marca aos 72."""
    with session_factory() as db:
        user = User(email="r@exemplo.com", password_hash="x", adult_confirmed_at=KICKOFF)
        home, away = Team(country="World", name="Casa"), Team(country="World", name="Fora")
        db.add_all([user, home, away])
        db.flush()
        match = Match(
            league="UCL",
            season="2026/27",
            kickoff_utc=KICKOFF,
            home_team_id=home.id,
            away_team_id=away.id,
            status="finished",
            source="api_football",
            home_goals=1,
            away_goals=0,
        )
        db.add(match)
        db.flush()
        shots = 0
        for minute in range(1, 91):
            if 50 <= minute <= 70:
                shots += 1  # um chute no gol por minuto
            goals = 1 if minute >= 72 else 0
            at = KICKOFF + timedelta(minutes=minute + (15 if minute > 45 else 0))
            db.add(
                LiveSnapshot(
                    source="api_football",
                    match_id=match.id,
                    captured_at=at,
                    status="1H" if minute <= 45 else ("FT" if minute == 90 else "2H"),
                    minute=minute,
                    extra=None,
                    home_goals=goals,
                    away_goals=0,
                    stats={"home": {"shots_on": shots, "shots": shots}, "away": {"shots_on": 0, "shots": 0}},
                )
            )
            db.add(
                LiveOdds(
                    match_id=match.id,
                    captured_at=at,
                    minute=minute,
                    home_goals=goals,
                    away_goals=0,
                    blocked=False,
                    markets={"next_goal": {"n": goals + 1, "home": 2.2, "none": 2.4, "away": 6.0}},
                )
            )
        db.add(
            LiveEvent(
                source="api_football",
                match_id=match.id,
                minute=72,
                extra=0,
                side="home",
                type="Goal",
                detail="Normal Goal",
                player="X",
                seen_at=KICKOFF + timedelta(minutes=88),
            )
        )
        db.commit()
        return session_factory, user.id, match.id


CONFIG = {"pressure_side": "home", "pressure_min": 50, "pressure_minutes": 3, "cooldown_minutes": 30}


def test_replay_uses_only_the_past_and_respects_cooldown(played):
    factory, _, _ = played
    with factory() as db:
        config = alerts.RuleConfig.model_validate(CONFIG)
        result = replay.replay(db, config, KICKOFF - timedelta(days=1), KICKOFF + timedelta(days=1))
        assert result.games == 1
        minutes = [e["minute"] for e in result.entries]
        # Dispara quando a pressão já está alta há 3 minutos (antes dos 72) e de novo só 30 minutos depois.
        assert minutes and minutes[0] < 60 and all(b - a >= 30 for a, b in zip(minutes, minutes[1:], strict=False))
        first = result.entries[0]
        assert first["odd"] == 2.2 and first["profit"] == pytest.approx(1.2)  # o próximo gol foi do mandante
        summary = result.summary()
        assert summary["settled"] >= 1 and summary["avg_odd"] == 2.2


def test_min_odd_waits_for_the_price(played):
    factory, _, _ = played
    with factory() as db:
        start, end = KICKOFF - timedelta(days=1), KICKOFF + timedelta(days=1)
        ok = replay.replay(db, alerts.RuleConfig.model_validate({**CONFIG, "min_odd": 2.2}), start, end)
        assert ok.entries and all(e["odd"] >= 2.2 for e in ok.entries)
        high = replay.replay(db, alerts.RuleConfig.model_validate({**CONFIG, "min_odd": 2.5}), start, end)
        assert high.entries == []  # odd do jogo é 2,2: nunca chega à mínima, não entra
    assert alerts.price_ok(alerts.RuleConfig(), 1.2)  # sem mínima, qualquer odd
    with pytest.raises(ValueError):
        alerts.RuleConfig.model_validate({"min_odd": 1.0})


def test_replay_period_filters_games(played):
    factory, _, _ = played
    with factory() as db:
        config = alerts.RuleConfig.model_validate(CONFIG)
        assert replay.replay(db, config, KICKOFF + timedelta(days=1), KICKOFF + timedelta(days=2)).games == 0


def test_each_new_variation_counts_once_in_n(played):
    factory, user_id, _ = played
    with factory() as db:
        before = trial_count(db, user_id)
        config = alerts.RuleConfig.model_validate(CONFIG)
        assert replay.record_exploration(db, user_id, config, KICKOFF) is True
        assert replay.record_exploration(db, user_id, config, KICKOFF) is False  # mesma variação: não conta de novo
        other = alerts.RuleConfig.model_validate({**CONFIG, "pressure_min": 55})
        assert replay.record_exploration(db, user_id, other, KICKOFF) is True
        assert trial_count(db, user_id) == before + 2


def test_journal_lists_entries_with_status_and_cumulative(played):
    factory, user_id, match_id = played
    with factory() as db:
        rule = AlertRule(user_id=user_id, created_at=KICKOFF, name="R", hypothesis="h" * 12, config=CONFIG, active=True)
        db.add(rule)
        db.flush()
        for minute, odd in ((55, 2.2), (60, None)):
            db.add(
                AlertEvent(
                    rule_id=rule.id,
                    match_id=match_id,
                    at=KICKOFF + timedelta(minutes=minute + 15),
                    minute=minute,
                    home_goals=0,
                    away_goals=0,
                    message="",
                    side="home",
                    market="next_goal_side",
                    odd=odd,
                    fair=0.4 if odd else None,
                )
            )
        db.commit()
        rows = journal.entries(db, user_id)
        assert [r.status for r in sorted(rows, key=lambda r: r.minute)] == ["ganhou", "sem odd"]
        won = next(r for r in rows if r.status == "ganhou")
        # Quando e como ficou decidida: o gol do mandante aos 72', com a hora em que a fonte mostrou o lance.
        assert won.decided_minute == 72 and won.decided_text == "Gol de Casa aos 72' (X)."
        assert won.decided_at == KICKOFF + timedelta(minutes=88)
        series = journal.cumulative(rows)
        assert series[rule.id][-1]["profit"] == pytest.approx(1.2)


def test_replay_api_counts_new_variation(client, auth_headers):
    body = {
        "config": CONFIG,
        "since": (KICKOFF - timedelta(days=1)).isoformat(),
        "until": (KICKOFF + timedelta(days=1)).isoformat(),
    }
    first = client.post("/api/live/replay", headers=auth_headers, json=body).json()
    again = client.post("/api/live/replay", headers=auth_headers, json=body).json()
    assert first["new_trial"] is True and again["new_trial"] is False
    assert again["trials_in_n"] == first["trials_in_n"]
    bad = client.post("/api/live/replay", headers=auth_headers, json={**body, "until": body["since"]})
    assert bad.status_code == 422
