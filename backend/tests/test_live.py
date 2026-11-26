"""Ao vivo (Fase 7): pressão sem dado futuro, modelo Poisson ao vivo, alertas, coletor com cota e rotas."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet

from intellisports.config import Settings
from intellisports.evaluation.trials import trial_count
from intellisports.models import AlertEvent, AlertRule, LiveEvent, LiveSnapshot, Match, Team, User
from intellisports.services import alerts, api_football, live, live_model, pressure
from intellisports.services.http import HttpResponse

KICKOFF = datetime(2026, 11, 24, 0, 0, tzinfo=UTC)


# --- Pressão -------------------------------------------------------------------------------------------------------


def snap(minute, home_shots_on=0, home_corners=0, away_shots_on=0):
    return pressure.SnapshotPoint(
        minute, {"shots_on": home_shots_on, "corners": home_corners}, {"shots_on": away_shots_on}
    )


def test_pressure_spreads_gains_and_decays():
    points = pressure.series([snap(2), snap(4, home_shots_on=2), snap(20, home_shots_on=2)])
    by_minute = {p.minute: p for p in points}
    # 2 finalizações no gol entre os minutos 2 e 4: 1 ponto por minuto, nos minutos 3 e 4.
    assert by_minute[3].home > 0 and by_minute[4].home > by_minute[3].home
    assert by_minute[10].home < by_minute[4].home  # decaimento
    assert by_minute[16].home == 0  # fora da janela de 10 minutos
    assert all(p.away == 0 for p in points)


def test_pressure_never_uses_later_snapshots():
    early = [snap(2), snap(10, home_corners=3)]
    later = [*early, snap(20, home_shots_on=5, away_shots_on=4)]
    first = {p.minute: p for p in pressure.series(early)}
    second = {p.minute: p for p in pressure.series(later)}
    assert all(first[m] == second[m] for m in first)


def test_tracking_started_mid_game_does_not_invent_past_pressure():
    points = pressure.series([snap(55, home_shots_on=6, home_corners=5), snap(57, home_shots_on=8, home_corners=5)])
    assert [p.minute for p in points] == [56, 57]  # antes da primeira foto, nada
    assert points[0].home > 0 and points[0].away == 0


def test_sustained_minutes():
    points = [pressure.PressurePoint(m, 70 if m >= 6 else 10, 0) for m in range(1, 11)]
    assert pressure.sustained_minutes(points, "home", 60) == 5
    assert pressure.sustained_minutes(points, "away", 60) == 0
    assert pressure.sustained_minutes(points, "either", 60) == 5


# --- Modelo ao vivo ------------------------------------------------------------------------------------------------


def test_prematch_lambdas_reproduce_market():
    lh, la = live_model.prematch_lambdas(0.50, 0.27, 0.23, 0.52)
    p = live_model.probabilities(lh, la, 0, 0, 0)
    assert p.home == pytest.approx(0.50, abs=0.02) and p.away == pytest.approx(0.23, abs=0.02)
    assert p.over_2_5 == pytest.approx(0.52, abs=0.03)
    assert lh > la


def test_probabilities_follow_score_clock_and_red_cards():
    lh, la = 1.5, 1.1
    start = live_model.probabilities(lh, la, 0, 0, 0)
    late_lead = live_model.probabilities(lh, la, 85, 1, 0)
    assert late_lead.home > 0.85 and late_lead.home > start.home
    over = live_model.probabilities(lh, la, 30, 2, 1)
    assert over.over_2_5 == pytest.approx(1.0)
    ended = live_model.probabilities(lh, la, 90, 0, 0, finished=True)
    assert ended.draw == pytest.approx(1.0) and ended.no_more_goals == pytest.approx(1.0)
    red = live_model.probabilities(lh, la, 30, 0, 0, red_home=1)
    normal = live_model.probabilities(lh, la, 30, 0, 0)
    assert red.home < normal.home and red.next_goal_away > normal.next_goal_away


# --- Alertas -------------------------------------------------------------------------------------------------------


def live_snapshot(minute, hg=0, ag=0, home=None, away=None):
    return SimpleNamespace(
        minute=minute, extra=None, home_goals=hg, away_goals=ag, stats={"home": home or {}, "away": away or {}}
    )


def test_rule_check_combines_minute_score_pressure_and_signals():
    config = alerts.RuleConfig(
        minute_from=60,
        minute_to=80,
        score_state="level",
        pressure_side="home",
        pressure_min=50,
        pressure_minutes=3,
        min_shots_on_10=1,
        min_corners_10=2,
    )
    snaps = [
        live_snapshot(58, home={"shots_on": 1, "corners": 1}),
        live_snapshot(70, home={"shots_on": 3, "corners": 4}),
    ]
    strong = [pressure.PressurePoint(m, 80, 5) for m in range(60, 71)]
    assert alerts.check(config, snaps, strong).ok
    weak = [pressure.PressurePoint(m, 20, 5) for m in range(60, 71)]
    assert not alerts.check(config, snaps, weak).ok
    few_corners = [live_snapshot(58, home={"shots_on": 1, "corners": 3}), snaps[1]]
    assert not alerts.check(config, few_corners, strong).ok  # só 1 escanteio nos últimos 10 minutos
    assert not alerts.check(config, [live_snapshot(70, 1, 0)], strong).ok  # placar não é empate
    with pytest.raises(ValueError):
        alerts.RuleConfig(minute_from=80, minute_to=60)


# --- Coletor -------------------------------------------------------------------------------------------------------


def fixture_payload(minute=30, status="1H", home_goals=0, events=None, stats=True):
    home_stats = [
        {"type": "Shots on Goal", "value": 3},
        {"type": "Corner Kicks", "value": 4},
        {"type": "Ball Possession", "value": "61%"},
        {"type": "expected_goals", "value": "0.84"},
    ]
    return {
        "fixture": {"id": 555, "timestamp": int(KICKOFF.timestamp()), "status": {"short": status, "elapsed": minute}},
        "league": {"id": 71},
        "teams": {"home": {"id": 1, "name": "Santos"}, "away": {"id": 2, "name": "Gremio"}},
        "goals": {"home": home_goals, "away": 1},
        "events": events
        or [
            {
                "time": {"elapsed": 14, "extra": None},
                "team": {"id": 2},
                "player": {"name": "Amuzu"},
                "type": "Goal",
                "detail": "Normal Goal",
            }
        ],
        "statistics": [{"team": {"id": 1}, "statistics": home_stats}, {"team": {"id": 2}, "statistics": []}]
        if stats
        else [],
    }


class FakeApi:
    def __init__(self, remaining=90):
        self.calls: list[str] = []
        self.remaining = remaining
        self.minute = 30
        self.status = "1H"

    def __call__(self, url, headers=None, **_):
        self.calls.append(url)
        self.remaining -= 1
        body = {"errors": [], "response": [fixture_payload(self.minute, self.status)]}
        return HttpResponse(
            200, body, {"x-ratelimit-requests-remaining": str(self.remaining), "x-ratelimit-requests-limit": "100"}
        )


@pytest.fixture
def setup(session_factory):
    settings = Settings(
        _env_file=None,
        database_url="sqlite://",
        jwt_secret="j" * 40,
        credentials_encryption_key=Fernet.generate_key().decode(),
        api_football_api_key="k" * 32,
    )
    with session_factory() as db:
        user = User(email="e@exemplo.com", password_hash="x", adult_confirmed_at=KICKOFF)
        santos, gremio = Team(country="Brazil", name="Santos"), Team(country="Brazil", name="Gremio")
        db.add_all([user, santos, gremio])
        db.flush()
        match = Match(
            league="BRASILEIRAO",
            season="2026",
            kickoff_utc=KICKOFF,
            home_team_id=santos.id,
            away_team_id=gremio.id,
            status="live",
            source="football_data_org",
        )
        db.add(match)
        db.commit()
        return session_factory, settings, user.id, match.id


def test_parse_fixture_normalizes_stats_and_events():
    state = api_football.parse_fixture(fixture_payload())
    assert state.stats["home"] == {"shots_on": 3.0, "corners": 4.0, "possession": 61.0, "xg": 0.84}
    assert state.events[0].side == "away" and state.events[0].player == "Amuzu"
    assert state.kickoff_utc == KICKOFF


def test_poll_links_then_collects_and_finishes(setup):
    factory, settings, user_id, match_id = setup
    api = FakeApi()
    with factory() as db:
        track = live.start(db, user_id, match_id, KICKOFF + timedelta(minutes=30))
        live.poll(db, settings, track, KICKOFF + timedelta(minutes=31), api)
        # Primeira vez: acha o jogo na lista ao vivo e depois busca o jogo pelo id (2 requisições).
        assert "live=all" in api.calls[0] and "id=555" in api.calls[1]
        assert db.get(Match, match_id).api_football_id == 555
        assert db.query(LiveSnapshot).count() == 1 and db.query(LiveEvent).count() == 1
        assert live.poll_due(db, settings, KICKOFF + timedelta(minutes=32), api) == 0  # ainda não venceu
        api.minute, api.status = 90, "FT"
        assert live.poll_due(db, settings, KICKOFF + timedelta(minutes=34), api) == 1
        assert len(api.calls) == 3 and db.query(LiveEvent).count() == 1  # evento repetido não duplica
        assert track.status == "finished" and db.get(Match, match_id).status == "finished"


def test_quota_reserve_stops_collection(setup):
    factory, settings, user_id, match_id = setup
    api = FakeApi(remaining=api_football.QUOTA_RESERVE + 1)
    with factory() as db:
        track = live.start(db, user_id, match_id, KICKOFF + timedelta(minutes=10))
        live.poll(db, settings, track, KICKOFF + timedelta(minutes=11), api)  # gasta 1: chega à reserva
        live.poll(db, settings, track, KICKOFF + timedelta(minutes=14), api)
        assert track.status == "error" and track.last_error == "quota_reserve"


def test_one_track_at_a_time_and_only_live_games(setup):
    factory, _, user_id, match_id = setup
    with factory() as db:
        with pytest.raises(live.LiveError) as error:
            live.start(db, user_id, match_id, KICKOFF - timedelta(hours=2))
        assert error.value.code == "not_live"
        live.start(db, user_id, match_id, KICKOFF + timedelta(minutes=5))
        other = Match(
            league="EPL",
            season="2026/27",
            kickoff_utc=KICKOFF,
            home_team_id=1,
            away_team_id=2,
            status="live",
            source="x",
        )
        db.add(other)
        db.commit()
        with pytest.raises(live.LiveError) as error:
            live.start(db, user_id, other.id, KICKOFF + timedelta(minutes=5))
        assert error.value.code == "limit"


def test_alert_fires_once_per_cooldown_and_rules_count_in_n(setup, monkeypatch):
    factory, settings, user_id, match_id = setup
    # Este cenário não tem odds ao vivo; sem preço a regra não dispararia (alerts.evaluate).
    monkeypatch.setattr(alerts, "market_at", lambda *a, **k: (None, 2.0, 0.45))
    with factory() as db:
        db.add(
            AlertRule(
                user_id=user_id,
                name="Empate ou atrás",
                hypothesis="Teste de alerta simples.",
                config=alerts.RuleConfig(pressure_side="none", minute_from=0).model_dump(),
                active=True,
            )
        )
        db.commit()
        assert trial_count(db, user_id) == 1
        api = FakeApi()
        track = live.start(db, user_id, match_id, KICKOFF + timedelta(minutes=30))
        live.poll(db, settings, track, KICKOFF + timedelta(minutes=31), api)
        live.poll(db, settings, track, KICKOFF + timedelta(minutes=34), api)  # mesmo minuto: silêncio
        assert db.query(AlertEvent).count() == 1
        assert "Santos 0 × 1 Gremio" in db.query(AlertEvent).one().message


# --- Rotas ---------------------------------------------------------------------------------------------------------


def test_api_rules_and_live_view(client, auth_headers):
    bad = client.post(
        "/api/live/rules",
        json={
            "name": "Ruim",
            "hypothesis": "Faixa de minutos invertida.",
            "config": {"minute_from": 80, "minute_to": 60},
        },
        headers=auth_headers,
    )
    assert bad.status_code == 422 and "minuto inicial" in bad.json()["detail"]["message"]
    ok = client.post(
        "/api/live/rules",
        json={
            "name": "Pressão no empate",
            "hypothesis": "Pressão sustentada no empate antecede gol.",
            "config": {"minute_from": 60, "minute_to": 80, "score_state": "level"},
        },
        headers=auth_headers,
    )
    assert ok.status_code == 201
    rules = client.get("/api/live/rules", headers=auth_headers).json()
    assert rules["trials_in_n"] == 1 and rules["rules"][0]["alerts"] == 0
    toggled = client.post(f"/api/live/rules/{ok.json()['id']}/toggle", headers=auth_headers).json()
    assert toggled["active"] is False
    overview = client.get("/api/live", headers=auth_headers).json()
    assert overview["matches"] == [] and overview["max_active"] == 1
    assert client.get("/api/live/matches/999", headers=auth_headers).status_code == 404
    assert client.post("/api/live/tracks", json={"match_id": 999}, headers=auth_headers).status_code == 404
