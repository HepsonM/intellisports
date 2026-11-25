"""Rotas da banca, das apostas, dos sinais e das odds."""

from datetime import UTC, datetime, timedelta

from intellisports.models import Match, OddsSnapshot, OddsSnapshotRun, Team


def add_match_with_odds(session_factory, minutes_old: int = 5) -> int:
    now = datetime.now(UTC)
    with session_factory() as db:
        home, away = Team(country="Italy", name="Inter"), Team(country="Italy", name="Milan")
        db.add_all([home, away])
        db.flush()
        match = Match(
            league="SERIE_A",
            season="2026/27",
            kickoff_utc=now + timedelta(hours=4),
            matchday=13,
            home_team_id=home.id,
            away_team_id=away.id,
            status="scheduled",
            source="football_data_org",
        )
        db.add(match)
        run = OddsSnapshotRun(
            captured_at=now - timedelta(minutes=minutes_old),
            league="SERIE_A",
            events=1,
            linked=1,
            unmatched=[],
            credits_remaining=420,
        )
        db.add(run)
        db.flush()
        for selection, price in {"home": 2.2, "draw": 3.3, "away": 3.4}.items():
            db.add(
                OddsSnapshot(
                    run_id=run.id,
                    captured_at=run.captured_at,
                    match_id=match.id,
                    bookmaker="market_avg",
                    market="1x2",
                    line=0.0,
                    selection=selection,
                    price=price,
                    books=7,
                )
            )
        db.commit()
        return match.id


def test_requires_login(client):
    for path in ("/api/betting/bankroll", "/api/betting/bets", "/api/betting/signals", "/api/odds/upcoming"):
        assert client.get(path).status_code == 401


def test_bankroll_starts_with_ceilings_and_no_bets(client, auth_headers):
    body = client.get("/api/betting/bankroll", headers=auth_headers).json()
    assert body["initial"] == body["balance"] == 1000.0
    assert body["can_bet"] is True and body["can_change_initial"] is True
    assert body["limits"] == body["ceilings"]
    assert body["ceilings"]["stake_fraction"] == 0.01 and body["ceilings"]["drawdown"] == 0.15
    assert [c["name"] for c in body["checks"]] == [
        "kill_switch",
        "voluntary_pause",
        "daily_loss",
        "drawdown",
        "exposure",
    ]


def test_preview_then_place_then_list(client, auth_headers, session_factory):
    match_id = add_match_with_odds(session_factory)
    request = {"match_id": match_id, "market": "1x2", "selection": "home"}
    preview = client.post("/api/betting/bets/preview", json=request, headers=auth_headers).json()
    assert preview["approved"] and preview["stake"] == 10.0 and preview["odd"] == 2.2
    assert preview["potential_profit"] == 12.0
    placed = client.post("/api/betting/bets", json=request, headers=auth_headers)
    assert placed.status_code == 201
    again = client.post("/api/betting/bets", json={**request, "selection": "away"}, headers=auth_headers)
    assert again.status_code == 409 and again.json()["detail"]["code"] == "vetoed"
    assert "Agente de Risco" in again.json()["detail"]["message"]
    bets = client.get("/api/betting/bets", headers=auth_headers).json()
    assert len(bets) == 1 and bets[0]["home"] == "Inter" and bets[0]["status"] == "open"
    bankroll = client.get("/api/betting/bankroll", headers=auth_headers).json()
    assert bankroll["open_stakes"] == 10.0 and bankroll["can_change_initial"] is False


def test_kill_switch_round_trip(client, auth_headers, session_factory):
    match_id = add_match_with_odds(session_factory)
    on = client.post("/api/betting/bankroll/kill-switch", json={"active": True}, headers=auth_headers).json()
    assert on["kill_switch"] is True and on["can_bet"] is False
    preview = client.post(
        "/api/betting/bets/preview",
        json={"match_id": match_id, "market": "1x2", "selection": "draw"},
        headers=auth_headers,
    ).json()
    assert preview["approved"] is False
    off = client.post("/api/betting/bankroll/kill-switch", json={"active": False}, headers=auth_headers).json()
    assert off["kill_switch"] is False
    kinds = [e["kind"] for e in client.get("/api/betting/events", headers=auth_headers).json()]
    assert kinds == ["kill_switch_off", "kill_switch_on"]


def test_limits_above_ceiling_are_refused_in_portuguese(client, auth_headers):
    current = client.get("/api/betting/bankroll", headers=auth_headers).json()["limits"]
    response = client.put(
        "/api/betting/bankroll/limits", json={**current, "stake_fraction": 0.02}, headers=auth_headers
    )
    assert response.status_code == 422 and "aposta máxima" in response.json()["detail"]["message"]
    tighter = client.put(
        "/api/betting/bankroll/limits", json={**current, "stake_fraction": 0.005}, headers=auth_headers
    )
    assert tighter.json()["limits"]["stake_fraction"] == 0.005


def test_initial_bankroll_bounds(client, auth_headers):
    assert client.post("/api/betting/bankroll/initial", json={"amount": 50}, headers=auth_headers).status_code == 422
    body = client.post("/api/betting/bankroll/initial", json={"amount": 2500}, headers=auth_headers).json()
    assert body["initial"] == body["balance"] == 2500.0


def test_review_without_pause(client, auth_headers):
    response = client.post("/api/betting/bankroll/review", headers=auth_headers)
    assert response.status_code == 409 and response.json()["detail"]["code"] == "not_paused"


def test_signals_empty_without_approved_components(client, auth_headers):
    body = client.get("/api/betting/signals", headers=auth_headers).json()
    assert body == {"components": [], "trials_registered": 0, "signals": []}
    generated = client.post("/api/betting/signals/generate", headers=auth_headers).json()
    assert generated["components"] == 0 and generated["created"] == 0 and generated["notes"]


def test_upcoming_odds_and_refresh_without_key(client, auth_headers, session_factory):
    add_match_with_odds(session_factory, minutes_old=45)
    body = client.get("/api/odds/upcoming", headers=auth_headers).json()
    assert body["credits_remaining"] == 420 and body["credit_reserve"] == 50
    (match,) = body["matches"]
    assert match["home"] == "Inter" and match["fresh"] is False
    assert match["markets"][0]["prices"]["home"] == 2.2
    refresh = client.post("/api/odds/refresh", json={"league": "SERIE_A"}, headers=auth_headers)
    assert refresh.status_code == 409 and refresh.json()["detail"]["code"] == "not_configured"
    assert client.post("/api/odds/refresh", json={"league": "XYZ"}, headers=auth_headers).status_code == 422
