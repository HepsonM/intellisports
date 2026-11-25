from intellisports.evaluation import trials as svc

CONTROL = {
    "name": "Favorito",
    "hypothesis": "Apostar sem vantagem só paga a margem.",
    "expected_result": "ROI negativo.",
    "config": {
        "kind": "control",
        "model": {"name": "market"},
        "leagues": ["EPL"],
        "evaluation_seasons": ["2019/20"],
        "betting": {"rule": "favorite"},
    },
}


def test_requires_login(client):
    assert client.get("/api/evaluation/trials").status_code == 401
    assert client.post("/api/evaluation/trials", json=CONTROL).status_code == 401


def test_options(client, auth_headers):
    body = client.get("/api/evaluation/options", headers=auth_headers).json()
    assert {lg["id"] for lg in body["leagues"]} == {"EPL", "SERIE_A", "LA_LIGA", "BUNDESLIGA", "BRASILEIRAO"}
    assert "market_max" not in body["price_sources"]
    assert body["limits"]["max_stake_fraction"] == 0.01 and body["criteria"]["min_bets"] == 300


def test_register_is_idempotent_and_controls_do_not_count(client, auth_headers):
    first = client.post("/api/evaluation/trials", json=CONTROL, headers=auth_headers)
    again = client.post("/api/evaluation/trials", json={**CONTROL, "name": "Outro"}, headers=auth_headers)
    assert first.status_code == 201 and again.status_code == 200
    assert again.json()["id"] == first.json()["id"] and again.json()["name"] == "Favorito"
    listing = client.get("/api/evaluation/trials", headers=auth_headers).json()
    assert listing["trials_in_n"] == 0 and len(listing["trials"]) == 1


def test_looser_criteria_are_refused_in_portuguese(client, auth_headers):
    loose = {**CONTROL, "config": {**CONTROL["config"], "criteria": {"min_bets": 50}}}
    response = client.post("/api/evaluation/trials", json=loose, headers=auth_headers)
    assert response.status_code == 422 and response.json()["detail"]["code"] == "invalid_config"
    strategy = {**CONTROL, "config": {**CONTROL["config"], "kind": "strategy"}}
    response = client.post("/api/evaluation/trials", json=strategy, headers=auth_headers)
    assert "controle" in response.json()["detail"]["message"]


def test_run_starts_in_background_and_cannot_overlap(client, auth_headers, monkeypatch):
    started = []
    monkeypatch.setattr(svc, "run_in_background", lambda factory, trial_id, run_id: started.append(run_id))
    trial_id = client.post("/api/evaluation/trials", json=CONTROL, headers=auth_headers).json()["id"]
    response = client.post(f"/api/evaluation/trials/{trial_id}/runs", headers=auth_headers)
    assert response.status_code == 202 and response.json()["status"] == "running" and len(started) == 1
    again = client.post(f"/api/evaluation/trials/{trial_id}/runs", headers=auth_headers)
    assert again.status_code == 409 and again.json()["detail"]["code"] == "already_running"
    detail = client.get(f"/api/evaluation/trials/{trial_id}", headers=auth_headers).json()
    assert detail["latest_status"] == "running" and detail["report"] is None and len(detail["runs"]) == 1


def test_unknown_trial(client, auth_headers):
    missing = "00000000-0000-0000-0000-000000000000"
    assert client.get(f"/api/evaluation/trials/{missing}", headers=auth_headers).status_code == 404
