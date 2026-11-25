"""Alertas com condições novas (xG, chutes, posse, vermelho, forte pressão) e com o mercado ao vivo do disparo:
odd gravada, liquidação do "próximo gol do time em foco" e de "mais gols na linha", e o resultado da regra."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.models import AlertEvent, AlertRule, LiveEvent, LiveOdds, LiveSnapshot, Match, Team, User
from intellisports.services import alerts

KICKOFF = datetime(2026, 11, 25, 20, 0, tzinfo=UTC)


@pytest.fixture
def game(session_factory):
    with session_factory() as db:
        user = User(email="a@exemplo.com", password_hash="x", adult_confirmed_at=KICKOFF)
        home, away = Team(country="World", name="Casa"), Team(country="World", name="Fora")
        db.add_all([user, home, away])
        db.flush()
        match = Match(
            league="UCL",
            season="2026/27",
            kickoff_utc=KICKOFF,
            home_team_id=home.id,
            away_team_id=away.id,
            status="live",
            source="api_football",
        )
        db.add(match)
        db.flush()
        # 70 minutos com o mandante chutando no gol a cada 2 minutos e com a bola.
        for minute in range(2, 72, 2):
            db.add(
                LiveSnapshot(
                    source="api_football",
                    match_id=match.id,
                    captured_at=KICKOFF + timedelta(minutes=minute),
                    status="2H",
                    minute=minute,
                    extra=None,
                    home_goals=0,
                    away_goals=0,
                    stats={
                        "home": {"shots_on": minute / 2, "shots": minute, "xg": minute / 40, "possession": 62},
                        "away": {"shots_on": 0, "shots": 1, "xg": 0.05, "possession": 38},
                    },
                )
            )
        db.add(
            LiveOdds(
                match_id=match.id,
                captured_at=KICKOFF + timedelta(minutes=70),
                minute=70,
                home_goals=0,
                away_goals=0,
                blocked=False,
                markets={
                    "next_goal": {"n": 1, "home": 2.0, "none": 2.6, "away": 6.0},
                    "ou": {"line": 0.75, "over": 1.9, "under": 1.9},
                },
            )
        )
        db.commit()
        return session_factory, user.id, match.id


def rule(db, user_id, **config):
    r = AlertRule(user_id=user_id, created_at=KICKOFF, name="Teste", hypothesis="h" * 12, config=config, active=True)
    db.add(r)
    db.commit()
    return r


def test_new_conditions_and_market_recorded_at_trigger(game):
    factory, user_id, match_id = game
    with factory() as db:
        match = db.get(Match, match_id)
        strict = rule(db, user_id, pressure_side="either", pressure_min=30, min_xg_10=0.2, min_possession_5=55)
        too_much = rule(db, user_id, pressure_side="either", pressure_min=30, min_xg_10=3.0)
        red = rule(db, user_id, pressure_side="either", pressure_min=30, red_card="opponent_down")
        fired = alerts.evaluate(db, user_id, match, KICKOFF + timedelta(minutes=70))
        assert [e.rule_id for e in fired] == [strict.id]  # xG alto demais e "adversário com um a menos" não disparam
        event = fired[0]
        assert event.side == "home" and event.market == "next_goal_side" and event.odd == 2.0
        assert 0.45 < event.fair < 0.5 and "odd 2.00" in event.message
        assert too_much.id and red.id


def test_settle_next_goal_and_over_line(game):
    factory, user_id, match_id = game
    with factory() as db:
        match = db.get(Match, match_id)
        r = rule(db, user_id, pressure_side="home", pressure_min=30)
        over = rule(db, user_id, pressure_side="none", minute_from=60)  # sem time em foco: mercado de gols
        assert alerts.RuleConfig.model_validate(over.config).target == "over_main"
        fired = alerts.evaluate(db, user_id, match, KICKOFF + timedelta(minutes=70))
        by_rule = {e.rule_id: e for e in fired}
        assert by_rule[over.id].line == 0.75 and by_rule[over.id].odd == 1.9
        assert alerts.settle(db, by_rule[r.id]) is None  # ainda sem gol e jogo em andamento
        db.add(
            LiveEvent(
                source="api_football",
                match_id=match_id,
                minute=78,
                extra=0,
                side="home",
                type="Goal",
                detail="Normal Goal",
                player="X",
                seen_at=KICKOFF + timedelta(minutes=79),
            )
        )
        match.status, match.home_goals, match.away_goals = "finished", 1, 0
        db.commit()
        assert alerts.settle(db, by_rule[r.id]) == pytest.approx(1.0)  # odd 2,00: ganhou 1 unidade
        # Linha 0,75 com 1 gol: meia vitória (metade em 0,5 ganha, metade em 1,0 devolvida).
        assert alerts.settle(db, by_rule[over.id]) == pytest.approx(0.45)
        stats = alerts.rule_stats(db, over.id)
        assert stats.settled == 1 and stats.wins == 0.5 and stats.avg_odd == 1.9


def test_alert_without_fresh_market_still_fires_without_odd(game):
    factory, user_id, match_id = game
    with factory() as db:
        db.query(LiveOdds).update({LiveOdds.blocked: True})  # casa travou as apostas naquele minuto
        db.commit()
        r = rule(db, user_id, pressure_side="home", pressure_min=30)
        fired = alerts.evaluate(db, user_id, db.get(Match, match_id), KICKOFF + timedelta(minutes=70))
        assert len(fired) == 1 and fired[0].odd is None and alerts.settle(db, fired[0]) is None
        assert alerts.rule_stats(db, r.id).with_odds == 0
        assert db.query(AlertEvent).count() == 1
