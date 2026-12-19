"""Fase 9: protocolo congelado, teste da pressão sem o próprio lance e sem espiar, acompanhamento automático pela regra
do protocolo e coleta automática."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet

from intellisports.config import Settings
from intellisports.evaluation.trials import trial_count
from intellisports.models import (
    DataImport,
    JobRun,
    LiveEvent,
    LiveSnapshot,
    LiveTrack,
    Match,
    Team,
    User,
)
from intellisports.services import (
    calibration,
    collection,
    lab,
    line_value_protocol,
    lines,
    live,
    live_feed,
    observation,
    prelive_journal,
    team_history,
)
from intellisports.services import football_data_org as fdorg
from intellisports.services.http import HttpResponse

NOW = datetime(2026, 11, 24, 18, 0, tzinfo=UTC)


@pytest.fixture
def settings():
    return Settings(
        _env_file=None,
        database_url="sqlite://",
        jwt_secret="j" * 40,
        credentials_encryption_key=Fernet.generate_key().decode(),
        api_football_api_key="k" * 32,
    )


@pytest.fixture
def world(session_factory):
    with session_factory() as db:
        user = User(email="o@exemplo.com", password_hash="x", adult_confirmed_at=NOW)
        teams = [Team(country="England", name=f"Time {i}") for i in range(6)]
        db.add_all([user, *teams])
        db.commit()
        return session_factory, user.id, [t.id for t in teams]


def add_match(db, teams, league="EPL", kickoff=NOW, status="scheduled", pair=(0, 1)):
    match = Match(
        league=league,
        season="2026/27" if league != "BRASILEIRAO" else "2026",
        kickoff_utc=kickoff,
        home_team_id=teams[pair[0]],
        away_team_id=teams[pair[1]],
        status=status,
        source="football_data_org",
    )
    db.add(match)
    db.commit()
    return match


# --- Pressão antes do gol --------------------------------------------------------------------------------------------


def snap(minute, home_on=0.0, away_on=0.0, hg=0, ag=0):
    return SimpleNamespace(
        minute=minute,
        home_goals=hg,
        away_goals=ag,
        stats={"home": {"shots_on": home_on}, "away": {"shots_on": away_on}},
    )


def goal(minute, side, detail="Normal Goal"):
    return SimpleNamespace(minute=minute, side=side, type="Goal", detail=detail)


def test_goal_pressure_ignores_the_goal_itself_and_later_snapshots():
    snaps = [snap(2), snap(4), snap(6, home_on=3), snap(8, home_on=3)]
    base = observation.goal_pressure(snaps, [goal(10, "home")], (1.4, 1.1), 1)
    # A foto do minuto 10 traz o próprio lance do gol (e muito mais): não pode mudar a pressão medida.
    later = [*snaps, snap(10, home_on=9, away_on=7, hg=1), snap(12, home_on=9, away_on=9, hg=1)]
    again = observation.goal_pressure(later, [goal(10, "home")], (1.4, 1.1), 1)
    assert base == again
    g = base[0]
    assert g.pressure_home > 0 and g.pressure_away == 0 and g.leader == "home" and g.leader_scored
    assert 0.5 < g.p_home_next < 0.6  # só a força dos times: 1,4 contra 1,1


def test_goal_pressure_skips_own_goals_missed_penalties_and_stale_snapshots():
    snaps = [snap(2), snap(4, home_on=2)]
    events = [goal(5, "home", "Own Goal"), goal(6, "away", "Missed Penalty"), goal(20, "home")]
    # Gol contra e pênalti perdido ficam fora; o gol do minuto 20 tem a última foto 16 minutos antes: velha demais.
    assert observation.goal_pressure(snaps, events, (1.4, 1.1), 1) == []


def test_red_card_before_the_goal_moves_the_expected_share():
    snaps = [snap(2), snap(4, away_on=3)]
    normal = observation.goal_pressure(snaps, [goal(6, "away")], (1.4, 1.1), 1)[0]
    red = SimpleNamespace(minute=3, side="home", type="Card", detail="Red Card")
    with_red = observation.goal_pressure(snaps, [red, goal(6, "away")], (1.4, 1.1), 1)[0]
    assert with_red.p_home_next < normal.p_home_next


def pg(gap, leader_scored, p_leader=0.5):
    scorer = "home" if leader_scored else "away"
    return observation.PressureGoal(1, 50, scorer, 10.0 + gap, 10.0, p_leader)


def test_pressure_test_compares_with_the_model_not_with_half():
    # O time pressionando é sempre o favorito (p = 0,7) e marca 70% das vezes: nenhuma informação a mais.
    fair = [pg(15, i % 10 < 7, 0.7) for i in range(100)]
    result = observation.pressure_test(fair)
    assert result["qualified"] == 100 and result["p_value"] == pytest.approx(0.5, abs=0.01)
    strong = [pg(15, i % 10 < 9, 0.6) for i in range(100)]
    assert observation.pressure_test(strong)["p_value"] < 0.001
    small_gap = [pg(5, True) for _ in range(10)]
    assert observation.pressure_test(small_gap)["qualified"] == 0


# --- Protocolo, N e relatório ----------------------------------------------------------------------------------------


def test_start_freezes_protocol_counts_in_n_and_finish_waits(world):
    factory, user_id, _ = world
    with factory() as db:
        user = db.get(User, user_id)
        assert trial_count(db, user_id) == 0
        obs = observation.start(db, user, NOW)
        assert obs.protocol_hash == observation.protocol_hash(observation.PROTOCOL)
        assert (obs.min_end_at.replace(tzinfo=UTC) - NOW).days == observation.MIN_DAYS
        assert trial_count(db, user_id) == 1  # a hipótese da pressão
        with pytest.raises(observation.ObservationError) as error:
            observation.start(db, user, NOW + timedelta(days=1))
        assert error.value.code == "already_started"
        with pytest.raises(observation.ObservationError) as error:
            observation.finish(db, obs, NOW + timedelta(days=30))
        assert error.value.code == "too_soon"
        final = observation.finish(db, obs, NOW + timedelta(days=92))
        assert final["final"] and obs.final_report == final and not obs.auto_track
        with pytest.raises(observation.ObservationError):
            observation.finish(db, obs, NOW + timedelta(days=93))


def record_game(db, user_id, match, started):
    db.add(LiveTrack(user_id=user_id, match_id=match.id, started_at=started, status="finished", polls=3))
    for minute, home_on in ((2, 0), (4, 3), (6, 3)):
        db.add(
            LiveSnapshot(
                match_id=match.id,
                captured_at=started + timedelta(minutes=minute),
                status="1H",
                minute=minute,
                extra=0,
                home_goals=0,
                away_goals=0,
                stats={"home": {"shots_on": home_on}, "away": {}},
            )
        )
    db.add(LiveEvent(match_id=match.id, minute=8, extra=0, side="home", type="Goal", detail="Normal Goal", player="A"))
    db.commit()


def test_pressure_result_hidden_until_stop_rule(world):
    factory, user_id, teams = world
    with factory() as db:
        obs = observation.start(db, db.get(User, user_id), NOW)
        old = add_match(db, teams, kickoff=NOW - timedelta(days=1), status="finished", pair=(2, 3))
        record_game(db, user_id, old, NOW - timedelta(days=1))  # antes do início: fora da amostra
        new = add_match(db, teams, kickoff=NOW + timedelta(days=1), status="finished")
        record_game(db, user_id, new, NOW + timedelta(days=1))
        section = observation.pressure_section(db, obs, NOW + timedelta(days=2), final=False)
        assert section["games"] == 1 and section["goals"] == 1 and section["qualified"] == 1
        assert not section["ready"] and section["result"] is None and section["verdict"] is None
        final = observation.pressure_section(db, obs, NOW + timedelta(days=92), final=True)
        assert final["verdict"] == "inconclusive" and final["result"]["qualified"] == 1


# --- Acompanhamento automático -------------------------------------------------------------------------------------


def test_auto_track_follows_the_protocol_rule(world, settings):
    factory, user_id, teams = world
    with factory() as db:
        observation.start(db, db.get(User, user_id), NOW)
        late = add_match(db, teams, league="BRASILEIRAO", kickoff=NOW - timedelta(minutes=5), pair=(0, 1))
        add_match(db, teams, league="SERIE_A", kickoff=NOW - timedelta(minutes=5), pair=(2, 3))
        early = add_match(db, teams, league="LA_LIGA", kickoff=NOW - timedelta(minutes=10), pair=(4, 5))
        assert observation.auto_track_candidate(db, user_id, NOW - timedelta(minutes=9)) is None  # 1 min: cedo
        assert observation.auto_track_candidate(db, user_id, NOW).id == early.id  # o apito mais antigo
        db.add(LiveTrack(user_id=user_id, match_id=early.id, started_at=NOW, status="stopped", polls=0))
        db.commit()
        # Mesmo horário: vale a ordem fixa das ligas (Serie A antes do Brasileirão), nunca o jogo "mais interessante".
        assert observation.auto_track_candidate(db, user_id, NOW).league == "SERIE_A"
        assert late.id != observation.auto_track_candidate(db, user_id, NOW).id

        assert observation.auto_track(db, settings, NOW) == 1
        assert observation.auto_track(db, settings, NOW) == 0  # um jogo por vez
        assert len(live.active_tracks(db, user_id)) == 1


def test_auto_track_respects_quota_and_switch(world, settings):
    factory, user_id, teams = world
    with factory() as db:
        obs = observation.start(db, db.get(User, user_id), NOW)
        add_match(db, teams, kickoff=NOW - timedelta(minutes=5))
        from intellisports.models import SourceQuota

        db.add(SourceQuota(source="api_football", remaining=observation.AUTO_TRACK_MIN_QUOTA - 1, updated_at=NOW))
        db.commit()
        assert observation.auto_track(db, settings, NOW) == 0  # cota curta: não começa um jogo que não termina
        db.get(SourceQuota, "api_football").remaining = 95
        observation.set_auto_track(db, obs, False)
        assert observation.auto_track(db, settings, NOW) == 0
        observation.set_auto_track(db, obs, True)
        assert observation.auto_track(db, settings, NOW) == 1


def test_link_gives_up_after_30_minutes(world, settings):
    factory, user_id, teams = world
    match_kickoff = NOW - timedelta(minutes=5)
    calls = []

    def empty_live(url, headers=None, **_):
        calls.append(url)
        return HttpResponse(200, {"errors": [], "response": []}, {"x-ratelimit-requests-remaining": "80"})

    with factory() as db:
        match = add_match(db, teams, kickoff=match_kickoff, status="live")
        track = live.start(db, user_id, match.id, NOW)
        live.poll(db, settings, track, NOW + timedelta(minutes=2), empty_live)
        assert track.status == "active" and track.last_error == "not_found_live"
        live.poll(db, settings, track, NOW + timedelta(minutes=31), empty_live)
        assert track.status == "error" and len(calls) == 2


# --- Coleta automática -----------------------------------------------------------------------------------------------


def test_closing_job_waits_for_dawn_and_new_games(world):
    factory, _, teams = world
    with factory() as db:
        job = next(j for j in collection.JOBS if j.name == "closing")
        assert not collection.is_due(db, job, NOW.replace(hour=3))
        assert collection.is_due(db, job, NOW.replace(hour=7))
        assert collection.leagues_with_new_games(db, NOW) == []
        add_match(db, teams, kickoff=NOW - timedelta(hours=5), status="finished")
        assert [lg.id for lg in collection.leagues_with_new_games(db, NOW)] == ["EPL"]
        db.add(
            DataImport(
                source="oddspapi",
                league="EPL",
                season="2026/27",
                file_sha256="x" * 64,
                matches=1,
                quotes=1,
                skipped_rows=0,
                imported_at=NOW - timedelta(hours=1),
            )
        )
        db.commit()
        assert collection.leagues_with_new_games(db, NOW) == []  # já importado


def test_csv_job_skips_identical_files(world, monkeypatch, tmp_path):
    factory, _, _ = world
    monkeypatch.setattr(collection, "CSV_DIR", tmp_path)
    raw = b"Div,Date,HomeTeam,AwayTeam\n"
    with factory() as db:
        for league in collection.LEAGUES.values():
            season = collection.seasons_for(league)[-1]
            db.add(
                DataImport(
                    source="football_data_co_uk",
                    league=league.id,
                    season=season,
                    file_sha256=hashlib.sha256(raw).hexdigest(),
                    matches=1,
                    quotes=1,
                    skipped_rows=0,
                )
            )
        db.commit()
        pauses = []
        detail = collection.run_csv(db, NOW, pauses.append, lambda url: raw)
        assert detail.count("sem mudanças") == 5 and pauses == [collection.CSV_DELAY_SECONDS] * 4


def test_job_failure_is_recorded_without_source_text(world, settings, monkeypatch):
    factory, _, _ = world

    def broken(*_args, **_kwargs):
        raise fdorg.FootballDataOrgError("invalid_token")

    monkeypatch.setattr(collection, "run_calendar", broken)
    monkeypatch.setattr(collection, "run_closing", lambda *a, **k: "nada")
    monkeypatch.setattr(collection, "run_csv", lambda *a, **k: "nada")
    monkeypatch.setattr(live_feed, "run_schedule", lambda *a, **k: "nada")
    monkeypatch.setattr(lab, "run", lambda *a, **k: "nada")
    monkeypatch.setattr(team_history, "run", lambda *a, **k: "nada")
    monkeypatch.setattr(collection, "run_plan_status", lambda *a, **k: "nada")
    monkeypatch.setattr(lines, "project", lambda *a, **k: "nada")
    monkeypatch.setattr(live_feed, "run_early_odds", lambda *a, **k: "nada")
    monkeypatch.setattr(line_value_protocol, "run", lambda *a, **k: "nada")
    monkeypatch.setattr(prelive_journal, "run", lambda *a, **k: "nada")
    monkeypatch.setattr(calibration, "fit", lambda *a, **k: "nada")
    with factory() as db:
        assert collection.run_due(db, settings, NOW.replace(hour=7)) == [
            "calendar",
            "closing",
            "csv",
            "live_schedule",
            "lab",
            "team_history",
            "plan_status",
            "early_odds",
            "line_value",
            "prelive_journal",
            "calibration",
            "line_projections",
            "player_projections",
            "injuries",
            "player_stats",
            "strategy_review",
            "health",
        ]
        run = db.get(JobRun, "calendar")
        assert not run.ok and run.detail == "falha da fonte: invalid_token"
        assert collection.run_due(db, settings, NOW.replace(hour=7, minute=4)) == []  # nada vencido


# --- Rotas ---------------------------------------------------------------------------------------------------------


def test_api_start_report_and_finish(client, auth_headers):
    view = client.get("/api/observation", headers=auth_headers).json()
    assert view["started"] is False and view["protocol"]["version"] == 1
    assert len(view["collection"]) == len(collection.JOBS) == 17
    started = client.post("/api/observation/start", headers=auth_headers).json()
    assert started["started"] and started["report"]["pressure"]["result"] is None
    assert started["report"]["bets"]["all"]["bets"] == 0 and not started["can_finish"]
    again = client.post("/api/observation/start", headers=auth_headers)
    assert again.status_code == 409 and again.json()["detail"]["code"] == "already_started"
    early = client.post("/api/observation/finish", headers=auth_headers)
    assert early.status_code == 409 and early.json()["detail"]["code"] == "too_soon"
    off = client.put("/api/observation/auto-track", json={"active": False}, headers=auth_headers).json()
    assert off["auto_track"] is False


def test_ah_lines_are_kept_in_a_small_file(tmp_path):
    markets = [
        {
            "sportId": 10,
            "marketName": "Asian Handicap",
            "period": "fulltime",
            "marketId": 1068,
            "handicap": -0.5,
            "outcomes": [{"outcomeId": 1, "outcomeName": "1"}, {"outcomeId": 2, "outcomeName": "2"}],
        }
    ]
    (tmp_path / "markets.json").write_text(json.dumps(markets))
    first = collection.oddspapi_ah_lines("sem-chave", tmp_path)
    (tmp_path / "markets.json").unlink()  # a lista grande não é mais necessária
    assert collection.oddspapi_ah_lines("sem-chave", tmp_path) == first
    assert first["1068"].handicap == -0.5


def test_progress_lists_registered_protocols_without_results():
    rep = {
        "days_elapsed": 3,
        "days_total": 91,
        "final": False,
        "pressure_v2": {"registered": True, "qualified": 77, "target": 500, "games": 38, "protocol_hash": "747f552bxx"},
        "early_corners": {"registered": True, "calibration_games": 6, "calibration_target": 100, "test_games": 0},
        "line_value": {"registered": True, "collected": 0, "target": 300, "games": 5, "pending": 1, "result": None},
        "line_value_shots": {"registered": False},
    }
    items = {i["key"]: i for i in observation.progress(rep)}
    assert set(items) == {"observation", "pressure_v2", "early_corners", "line_value"}
    assert (items["pressure_v2"]["done"], items["pressure_v2"]["target"], items["pressure_v2"]["code"]) == (
        77,
        500,
        "747f552b",
    )
    assert items["early_corners"]["unit"] == "jogos de calibração"
    assert "1 aguardando resultado" in items["line_value"]["detail"]
    assert all("result" not in i for i in items.values())  # nada de resultado no Painel


def test_api_progress(client, auth_headers):
    assert client.get("/api/observation/progress", headers=auth_headers).json() == []


def test_verdict_of_answered_studies_in_plain_portuguese():
    """Cartões de Estudos (19/12/2026): estudo com resposta mostra o veredito e o resumo; antes disso, nada."""
    from intellisports.services import observation as obs

    assert obs.verdict_of({"ready": False, "verdict": "rejected"}) == (None, None)
    result = {"qualified": 500, "observed_rate": 0.57, "expected_rate": 0.5477, "p_value": 0.146}
    pressure = {"ready": True, "verdict": "rejected", "result": result}
    verdict, text = obs.verdict_of(pressure)
    assert verdict == "rejected" and "57,0%" in text and "54,8%" in text and "p = 0,15" in text
    clv = {
        "ready": True,
        "final": {"entries": 300, "clv": -0.0502, "p_value": 1.0, "roi": -0.207, "verdict": "rejected"},
    }
    verdict, text = obs.verdict_of(clv)
    assert verdict == "rejected" and "-5,0%" in text and "-20,7%" in text
