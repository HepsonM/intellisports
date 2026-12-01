"""Entradas num formato único: resultado de estudo guardado até a regra de parada, filtros e resumo por origem."""

from datetime import UTC, date, datetime, timedelta

from intellisports.models import Match, PaperBet, ProtocolRegistration, Team, User
from intellisports.services import entries

NOW = datetime(2026, 11, 27, 23, 0, tzinfo=UTC)


def _world(db):
    user = User(email="e@exemplo.com", password_hash="x", adult_confirmed_at=NOW)
    home, away = Team(country="Brazil", name="Fluminense"), Team(country="Brazil", name="Cruzeiro")
    db.add_all([user, home, away])
    db.flush()
    match = Match(
        league="BRASILEIRAO", season="2026", kickoff_utc=NOW, home_team_id=home.id, away_team_id=away.id,
        status="finished", source="football_data_org", home_goals=0, away_goals=1,
    )  # fmt: skip
    older = Match(
        league="BRASILEIRAO", season="2026", kickoff_utc=NOW - timedelta(days=5), home_team_id=away.id,
        away_team_id=home.id, status="finished", source="football_data_org", home_goals=1, away_goals=1,
    )  # fmt: skip
    db.add_all([match, older])
    db.flush()
    entry = {
        "match_id": match.id, "market": "cards", "kickoff": NOW.isoformat(), "line": 4.5, "side": "over",
        "odd": 2.05, "model": 0.52, "market_prob": 0.46, "edge": 0.06, "decided_at": NOW.isoformat(),
        "total": 6, "profit": 1.05, "closing_odd": 2.05, "clv": 0.0,
    }  # fmt: skip
    reg = ProtocolRegistration(
        user_id=user.id, key="line_value_cards_v1", registered_at=NOW - timedelta(days=1),
        protocol={"name": "Valor dos cartões"}, protocol_hash="x" * 64, result={"decided": {}, "entries": [entry]},
    )  # fmt: skip
    bet = PaperBet(
        user_id=user.id, match_id=older.id, origin="manual", market="1x2", line=0.0, selection="home", odd=2.4,
        price_source="market_avg", odds_captured_at=NOW - timedelta(days=5), stake=10.0, balance_before=1000.0,
        status="settled", outcome="perdeu", profit=-10.0, created_at=NOW - timedelta(days=5, hours=2),
    )  # fmt: skip
    db.add_all([reg, bet])
    db.commit()
    return user, reg, match


def test_study_entry_result_is_sealed_until_the_stop_rule(session_factory):
    with session_factory() as db:
        user, reg, _ = _world(db)
        listed = entries.listing(db, user.id, origin="study")
        assert len(listed["entries"]) == 1
        row = listed["entries"][0]
        # Opção A do usuário em 30/11/2026: o resultado de cada entrada também fica lacrado até a regra de parada.
        assert row["result_hidden"] and row["profit"] is None and row["result_text"] is None
        assert row["aggregate_hidden"]
        assert listed["summary"]["study"]["profit"] is None and listed["summary"]["study"]["hit_rate"] is None
        assert row["selection_label"] == "Mais de 4,5" and row["odd"] == 2.05 and row["status"] == "settled"
        assert row["home"] == "Fluminense" and row["origin_label"] == "Estudos"
        reg.finished_at = NOW
        db.commit()
        listed = entries.listing(db, user.id, origin="study")
        opened = listed["entries"][0]
        assert not opened["aggregate_hidden"] and listed["summary"]["study"]["profit"] == 1.05
        assert not opened["result_hidden"] and opened["profit"] == 1.05 and "ganhou" in opened["result_text"]


def test_filters_by_date_origin_and_summary(session_factory):
    with session_factory() as db:
        user, _, match = _world(db)
        everything = entries.listing(db, user.id)
        assert [r["origin"] for r in everything["entries"]] == ["study", "manual"]  # mais recente primeiro
        assert everything["summary"]["study"]["hidden"] == 1 and everything["summary"]["study"]["profit"] is None
        assert everything["summary"]["manual"]["profit"] == -10.0
        today = NOW.astimezone(entries.BRASILIA).date()
        only_today = entries.listing(db, user.id, date_from=today, date_to=today)["entries"]
        assert [r["origin"] for r in only_today] == ["study"]
        assert entries.listing(db, user.id, date_to=today - timedelta(days=1))["entries"][0]["origin"] == "manual"
        assert entries.listing(db, user.id, match_id=match.id)["entries"][0]["match_id"] == match.id
        assert entries.listing(db, user.id, status="pending")["entries"] == []
        assert isinstance(today, date)


def test_api_entries(client, auth_headers):
    body = client.get("/api/entries?origin=study&date_from=2026-11-01", headers=auth_headers).json()
    assert body["entries"] == [] and set(body["summary"]) == {
        "study",
        "journal",
        "multiple",
        "signal",
        "manual",
        "rule",
    }
    assert client.get("/api/entries?origin=x", headers=auth_headers).status_code == 422


def test_api_match_view(client, auth_headers, session_factory):
    assert client.get("/api/matches/999", headers=auth_headers).status_code == 404


def test_filter_by_study(session_factory):
    with session_factory() as db:
        user, _, _ = _world(db)
        assert len(entries.listing(db, user.id, study="line_value_cards_v1")["entries"]) == 1
        assert entries.listing(db, user.id, study="outro")["entries"] == []


def test_api_studies(client, auth_headers):
    body = client.get("/api/observation/studies", headers=auth_headers).json()
    assert body["studies"] == [] and isinstance(body["trials_in_n"], int)
