"""Regras pré-live: frequências só de jogos anteriores, odd da média e chance da Pinnacle, disparo uma vez antes do
apito, liquidação pelo placar, convivência com as regras ao vivo e criação pela API."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.evaluation.trials import trial_count
from intellisports.models import AlertEvent, AlertRule, Match, PrematchOdds, Team, User
from intellisports.services import alerts, prelive

KICKOFF = datetime(2026, 11, 29, 16, 0, tzinfo=UTC)
PRICES = {
    "pinnacle": {"1x2": {"home": 1.8, "draw": 3.8, "away": 4.6}, "ou2.5": {"over": 1.95, "under": 1.95}},
    "market_avg": {"1x2": {"home": 1.75, "draw": 3.7, "away": 4.4}, "ou2.5": {"over": 1.9, "under": 1.9}},
}


@pytest.fixture
def world(session_factory):
    with session_factory() as db:
        user = User(email="p@exemplo.com", password_hash="x", adult_confirmed_at=KICKOFF)
        teams = [Team(country="England", name=n) for n in ("Casa", "Fora", "Outro")]
        db.add_all([user, *teams])
        db.flush()
        home, away, other = (t.id for t in teams)
        # Histórico: o mandante em casa e o visitante fora, 10 jogos cada, quase sempre com 3+ gols.
        for i in range(10):
            for team_home, team_away in ((home, other), (other, away)):
                db.add(
                    Match(
                        league="EPL",
                        season=f"20{10 + i}/{11 + i}",
                        kickoff_utc=KICKOFF - timedelta(days=7 * (i + 1)),
                        home_team_id=team_home,
                        away_team_id=team_away,
                        status="finished",
                        source="football_data_co_uk",
                        home_goals=2 if i < 8 else 0,
                        away_goals=2 if i < 8 else 0,
                    )
                )
        match = Match(
            league="EPL",
            season="2026/27",
            kickoff_utc=KICKOFF,
            home_team_id=home,
            away_team_id=away,
            status="scheduled",
            source="football_data_org",
        )
        db.add(match)
        db.flush()
        db.add(
            PrematchOdds(
                match_id=match.id,
                source="api_football",
                captured_at=KICKOFF - timedelta(minutes=55),
                books=8,
                prices=PRICES,
            )
        )
        db.commit()
        return session_factory, user.id, match.id


def rule(db, user_id, **config):
    r = AlertRule(
        user_id=user_id,
        created_at=KICKOFF,
        name=f"Pré {len(config)}",
        hypothesis="h" * 12,
        config=prelive.PreliveConfig.model_validate({"kind": "prelive", **config}).model_dump(),
        active=True,
    )
    db.add(r)
    db.commit()
    return r


def test_fires_once_before_kickoff_with_average_price_and_pinnacle_fair(world):
    factory, user_id, match_id = world
    with factory() as db:
        match = db.get(Match, match_id)
        over = rule(db, user_id, target="pre_over25", min_over25=0.7, min_btts=0.7)  # 80% e 80% na amostra
        too_strict = rule(db, user_id, target="pre_over25", min_over25=0.9)
        edge = rule(db, user_id, target="pre_over25", min_edge=0.25, min_games=20)  # 80% contra 50%: +30 pontos
        odd_cap = rule(db, user_id, target="pre_home", odd_max=1.6)  # odd 1,75 fora da faixa
        fired = prelive.evaluate_match(db, match, KICKOFF - timedelta(minutes=50))
        assert {e.rule_id for e in fired} == {over.id, edge.id}
        event = next(e for e in fired if e.rule_id == over.id)
        assert event.odd == 1.9 and event.fair == pytest.approx(0.5) and event.line == 2.5 and event.minute == 0
        assert too_strict.id and odd_cap.id
        assert prelive.evaluate_match(db, match, KICKOFF - timedelta(minutes=10)) == []  # uma vez por jogo
        assert prelive.evaluate_match(db, match, KICKOFF + timedelta(minutes=1)) == []  # nunca depois do apito


def test_settles_by_final_score_and_live_engine_ignores_prelive(world):
    factory, user_id, match_id = world
    with factory() as db:
        match = db.get(Match, match_id)
        over = rule(db, user_id, target="pre_over25", min_over25=0.7)
        home = rule(db, user_id, target="pre_home", min_home_win=0.0)
        fired = {e.rule_id: e for e in prelive.evaluate_match(db, match, KICKOFF - timedelta(minutes=50))}
        assert alerts.settle(db, fired[over.id]) is None  # jogo ainda não terminou
        match.status, match.home_goals, match.away_goals = "finished", 2, 1
        db.commit()
        assert alerts.settle(db, fired[over.id]) == pytest.approx(0.9)
        assert alerts.settle(db, fired[home.id]) == pytest.approx(0.75)
        # O motor ao vivo não tenta ler a regra pré-live como regra ao vivo.
        assert alerts.evaluate(db, user_id, match, KICKOFF + timedelta(minutes=30)) == []
        assert db.query(AlertEvent).count() == 2


def test_api_creates_prelive_rule_and_defaults_count_in_n(client, auth_headers):
    body = {
        "name": "Pré-live teste",
        "hypothesis": "Frequência alta de gols antecede mais de 2,5.",
        "config": {"kind": "prelive", "target": "pre_over25", "min_over25": 0.7},
    }
    created = client.post("/api/live/rules", headers=auth_headers, json=body)
    assert created.status_code == 201 and created.json()["target"] == "pre_over25"
    bad = client.post(
        "/api/live/rules",
        headers=auth_headers,
        json={**body, "config": {"kind": "prelive", "odd_min": 3, "odd_max": 2}},
    )
    assert bad.status_code == 422
    before = client.get("/api/live/rules", headers=auth_headers).json()
    assert before["defaults_missing"] == len(alerts.DEFAULT_RULES) + len(prelive.PRELIVE_DEFAULT_RULES)
    made = client.post("/api/live/rules/defaults", headers=auth_headers).json()
    after = client.get("/api/live/rules", headers=auth_headers).json()
    assert len(made) == before["defaults_missing"] and after["defaults_missing"] == 0
    assert after["trials_in_n"] == before["trials_in_n"] + len(made)


def test_trial_count_ignores_prelive_in_live_hashes(world):
    factory, user_id, _ = world
    with factory() as db:
        n = trial_count(db, user_id)
        rule(db, user_id, target="pre_away")
        assert trial_count(db, user_id) == n + 1
