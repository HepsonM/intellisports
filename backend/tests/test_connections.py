"""Cofre de credenciais pela API e testes de conexão das fontes de dados (sem rede)."""

import json
import logging

import pytest

from intellisports.services import connections as svc
from intellisports.services.http import HttpNetworkError, HttpResponse

TOKEN = "abcdef0123456789abcdef0123456789"  # gitleaks:allow (valor falso de teste)


def test_catalog_has_only_data_sources_and_claude(client, auth_headers):
    """Nenhuma casa de apostas ou exchange. O WhatsApp (Stevo) é só o aviso pessoal ao próprio usuário."""
    providers = {item["provider"] for item in client.get("/api/connections", headers=auth_headers).json()}
    assert providers == {
        "football_data_org",
        "the_odds_api",
        "oddspapi",
        "api_football",
        "sportmonks",
        "anthropic",
        "stevo",
    }


def test_save_never_returns_or_stores_plain_secret(client, auth_headers, session_factory):
    response = client.put(
        "/api/connections/football_data_org", headers=auth_headers, json={"values": {"api_token": TOKEN}}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["masked"] == {"api_token": "****" + TOKEN[-4:]}
    assert body["status"] == "not_tested"
    assert TOKEN not in json.dumps(client.get("/api/connections", headers=auth_headers).json())

    from intellisports.models import Credential

    with session_factory() as session:
        row = session.query(Credential).one()
        assert row.ciphertext and TOKEN not in row.ciphertext


def test_save_does_not_log_secret(client, auth_headers, caplog):
    with caplog.at_level(logging.INFO):
        client.put("/api/connections/the_odds_api", headers=auth_headers, json={"values": {"api_key": TOKEN}})
    assert TOKEN not in caplog.text


@pytest.mark.parametrize("values", [{}, {"api_token": ""}, {"api_token": "tem espaço no meio 123"}, {"x": TOKEN}])
def test_invalid_fields(client, auth_headers, values):
    response = client.put("/api/connections/football_data_org", headers=auth_headers, json={"values": values})
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_fields"


def test_unknown_provider(client, auth_headers):
    response = client.put("/api/connections/bet365", headers=auth_headers, json={"values": {"api_key": TOKEN}})
    assert response.status_code == 404


def test_env_key_is_masked(client, auth_headers, settings):
    settings.the_odds_api_key = type(settings.the_odds_api_key)(TOKEN)
    item = next(
        c for c in client.get("/api/connections", headers=auth_headers).json() if c["provider"] == "the_odds_api"
    )
    assert item["source"] == "env" and item["masked"] == {"api_key": "****" + TOKEN[-4:]}


def test_oddspapi_is_testable(client, auth_headers, monkeypatch):
    client.put("/api/connections/oddspapi", headers=auth_headers, json={"values": {"api_key": TOKEN}})
    monkeypatch.setattr(svc, "run_test", lambda provider, values: svc.ConnectionResult(True, "ok", "Chave validada."))
    response = client.post("/api/connections/oddspapi/test", headers=auth_headers)
    assert response.status_code == 200 and response.json()["connection"]["status"] == "connected"


def test_oddspapi_reports_quota_and_never_the_key():
    body = {
        "api_key": TOKEN,
        "subscriptions": [
            {"request_count": 6, "request_limit": 250, "is_active": True, "bookmakers": {"pinnacle": {}, "bet365": {}}}
        ],
    }
    calls = []
    result = svc.test_oddspapi(TOKEN, _fetch(HttpResponse(200, body), calls=calls))
    assert result.ok and result.facts == {"Requisições usadas no mês": "6 de 250", "Pinnacle disponível": "sim"}
    assert TOKEN not in str(result) and "/v4/account?" in calls[0][0]


@pytest.mark.parametrize("http_status,code", [(401, "invalid_key"), (429, "rate_limited"), (500, "unknown")])
def test_oddspapi_errors(http_status, code):
    result = svc.test_oddspapi(TOKEN, _fetch(HttpResponse(http_status, {"error": {"message": TOKEN}})))
    assert not result.ok and result.code == code and TOKEN not in result.message


def test_oddspapi_quota_exhausted():
    body = {"error": {"code": "REQUEST_LIMIT_EXCEEDED", "message": "limit"}}
    assert svc.test_oddspapi(TOKEN, _fetch(HttpResponse(429, body))).code == "quota_exhausted"


def test_test_endpoint_records_status(client, auth_headers, monkeypatch):
    client.put("/api/connections/football_data_org", headers=auth_headers, json={"values": {"api_token": TOKEN}})
    monkeypatch.setattr(svc, "run_test", lambda provider, values: svc.ConnectionResult(True, "ok", "Token validado."))
    response = client.post("/api/connections/football_data_org/test", headers=auth_headers)
    assert response.json()["connection"]["status"] == "connected"


# --- testes de cada fonte, com respostas simuladas ---------------------------------------------------------------


def _fetch(response=None, error=None, calls=None):
    def fake(url, headers=None):
        if calls is not None:
            calls.append((url, headers))
        if error:
            raise error
        return response

    return fake


def test_football_data_org_ok():
    competitions = [{"code": c} for c in ("PL", "SA", "PD", "BL1", "BSA", "CL")]
    calls = []
    result = svc.test_football_data_org(
        TOKEN,
        _fetch(HttpResponse(200, {"competitions": competitions}, {"x-requests-available-minute": "9"}), calls=calls),
    )
    assert result.ok and result.facts["Ligas do projeto disponíveis"] == "5 de 5"
    assert calls[0][1] == {"X-Auth-Token": TOKEN}


def test_football_data_org_missing_league():
    result = svc.test_football_data_org(TOKEN, _fetch(HttpResponse(200, {"competitions": [{"code": "PL"}]})))
    assert "faltam" in result.facts["Ligas do projeto disponíveis"]


@pytest.mark.parametrize(
    "http_status,code", [(400, "invalid_key"), (403, "invalid_key"), (429, "rate_limited"), (500, "unknown")]
)
def test_football_data_org_errors(http_status, code):
    result = svc.test_football_data_org(TOKEN, _fetch(HttpResponse(http_status, {"message": TOKEN})))
    assert not result.ok and result.code == code and TOKEN not in result.message


def test_network_error_message_has_no_url():
    result = svc.test_the_odds_api(TOKEN, _fetch(error=HttpNetworkError()))
    assert result.code == "network" and TOKEN not in result.message


def test_the_odds_api_ok_reports_credits():
    body = [{"key": "soccer_epl"}, {"key": "soccer_brazil_campeonato"}]
    headers = {"x-requests-remaining": "500", "x-requests-used": "0"}
    result = svc.test_the_odds_api(TOKEN, _fetch(HttpResponse(200, body, headers)))
    assert result.ok
    assert result.facts["Créditos restantes no mês"] == "500"
    assert result.facts["Ligas do projeto com odds abertas agora"].startswith("2 de 5")


def test_the_odds_api_invalid_key():
    assert svc.test_the_odds_api(TOKEN, _fetch(HttpResponse(401, {"message": "invalid"}))).code == "invalid_key"


def test_the_odds_api_unexpected_body():
    assert svc.test_the_odds_api(TOKEN, _fetch(HttpResponse(200, {"oops": 1}))).code == "unexpected_response"


def test_api_football_status_shows_plan_without_account_data():
    body = {
        "errors": [],
        "response": {
            "account": {"firstname": "Fulano", "email": "pessoa@exemplo.com"},
            "subscription": {"plan": "Free", "end": "2027-11-23T00:00:00+00:00", "active": True},
            "requests": {"current": 3, "limit_day": 100},
        },
    }
    result = svc.test_api_football("k" * 32, lambda url, **_: HttpResponse(200, body, {}))
    assert result.ok and result.facts["Plano"] == "Free" and result.facts["Requisições hoje"] == "3 de 100"
    assert "exemplo.com" not in str(result.facts) and "Fulano" not in str(result.facts)
    bad = svc.test_api_football("k" * 32, lambda url, **_: HttpResponse(200, {"errors": {"token": "Error"}}, {}))
    assert not bad.ok and bad.code == "invalid_key"


def test_sportmonks_lists_plan_leagues_with_token_in_header():
    seen = {}

    def fetch(url, headers=None, **_):
        seen["url"], seen["headers"] = url, headers
        body = {
            "data": [{"id": 271, "name": "Superliga"}, {"id": 501, "name": "Premiership"}],
            "rate_limit": {"remaining": 2999},
        }
        return HttpResponse(200, body, {})

    result = svc.test_sportmonks("t" * 60, fetch)
    assert result.ok and "t" * 60 not in seen["url"] and seen["headers"] == {"Authorization": "t" * 60}
    assert result.facts["Ligas no plano"] == "Premiership, Superliga"
    assert result.facts["Ligas do projeto disponíveis"].startswith("0 de 6")
    assert svc.test_sportmonks("t" * 60, lambda url, **_: HttpResponse(401, {}, {})).code == "invalid_key"
