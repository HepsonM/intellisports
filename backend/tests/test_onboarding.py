"""Onboarding: 9 passos, progresso salvo, passos de fases futuras bloqueados."""

from intellisports.services import connections as svc


def test_initial_state(client, auth_headers):
    body = client.get("/api/onboarding", headers=auth_headers).json()
    assert body["current_step"] == 1 and body["progress_pct"] == 0
    assert len(body["steps"]) == 9
    # Fase 7: o passo 9 (ao vivo: pressão e alertas) ficou disponível; todos os passos estão liberados.
    assert [s["available"] for s in body["steps"]] == [True] * 9


def test_complete_advances(client, auth_headers):
    body = client.post("/api/onboarding/steps/1/complete", headers=auth_headers).json()
    assert body["current_step"] == 2 and body["steps"][0]["completed"]


def test_future_step_blocked(client, auth_headers, monkeypatch):
    from intellisports.services import onboarding as onboarding_service

    monkeypatch.setattr(onboarding_service, "CURRENT_PHASE", 6)
    response = client.post("/api/onboarding/steps/9/complete", headers=auth_headers)
    assert response.status_code == 409 and response.json()["detail"]["code"] == "not_available"


def test_data_step_requires_connected_source(client, auth_headers, monkeypatch):
    blocked = client.post("/api/onboarding/steps/5/complete", headers=auth_headers)
    assert blocked.json()["detail"]["code"] == "connection_required"

    client.put("/api/connections/the_odds_api", headers=auth_headers, json={"values": {"api_key": "a" * 32}})
    monkeypatch.setattr(svc, "run_test", lambda provider, values: svc.ConnectionResult(True, "ok", "ok"))
    client.post("/api/connections/the_odds_api/test", headers=auth_headers)
    assert client.post("/api/onboarding/steps/5/complete", headers=auth_headers).status_code == 200


def test_unknown_step(client, auth_headers):
    assert client.put("/api/onboarding/current", headers=auth_headers, json={"step": 42}).status_code == 404
