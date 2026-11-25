"""Cadastro (18+), login, limite de tentativas, sessão com refresh rotativo e 2FA."""

import pyotp

from tests.conftest import EMAIL, PASSWORD


def _register(client, **overrides):
    body = {"email": EMAIL, "password": PASSWORD, "adult_confirmed": True, **overrides}
    return client.post("/api/auth/register", json=body)


def test_register_requires_adult_confirmation(client):
    assert _register(client, adult_confirmed=False).status_code == 422
    body = {"email": EMAIL, "password": PASSWORD}
    assert client.post("/api/auth/register", json=body).status_code == 422
    assert client.get("/api/auth/status").json() == {"needs_setup": True}


def test_register_only_first_account(client):
    assert _register(client).status_code == 201
    second = _register(client, email="outra@exemplo.com")
    assert second.status_code == 403
    assert second.json()["detail"]["code"] == "registration_closed"


def test_short_password_refused(client):
    assert _register(client, password="curta").status_code == 422


def test_login_and_me(client, auth_headers):
    response = client.post("/api/auth/login", json={"email": EMAIL.upper(), "password": PASSWORD})
    assert response.status_code == 200
    token = response.json()["access_token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.json() == {"email": EMAIL, "totp_enabled": False}


def test_wrong_password_has_standard_error(client, auth_headers):
    response = client.post("/api/auth/login", json={"email": EMAIL, "password": "senha-errada-123"})
    assert response.status_code == 401
    assert response.json() == {"detail": {"code": "invalid_credentials", "message": "E-mail ou senha incorretos."}}


def test_lockout_after_five_failures(client, auth_headers):
    for _ in range(5):
        client.post("/api/auth/login", json={"email": EMAIL, "password": "senha-errada-123"})
    locked = client.post("/api/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert locked.status_code == 429
    assert locked.headers["Retry-After"] == "900"


def test_unknown_email_counts_as_failure(client):
    for _ in range(5):
        client.post("/api/auth/login", json={"email": "ninguem@exemplo.com", "password": "x" * 12})
    assert client.post("/api/auth/login", json={"email": "ninguem@exemplo.com", "password": "x"}).status_code == 429


def test_protected_route_requires_token(client):
    response = client.get("/api/auth/me")
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "not_authenticated"


def test_refresh_rotates_and_detects_reuse(client, auth_headers):
    old_cookie = client.cookies.get("is_refresh")
    assert old_cookie
    first = client.post("/api/auth/refresh")
    assert first.status_code == 200
    new_cookie = client.cookies.get("is_refresh")
    assert new_cookie and new_cookie != old_cookie

    # Reapresentar o token antigo derruba todas as sessões, inclusive a nova.
    _use_cookie(client, old_cookie)
    assert client.post("/api/auth/refresh").status_code == 401
    _use_cookie(client, new_cookie)
    assert client.post("/api/auth/refresh").status_code == 401


def _use_cookie(client, value):
    client.cookies.clear()
    client.cookies.set("is_refresh", value)


def test_logout_revokes_refresh(client, auth_headers):
    cookie = client.cookies.get("is_refresh")
    assert client.post("/api/auth/logout").status_code == 204
    _use_cookie(client, cookie)
    assert client.post("/api/auth/refresh").status_code == 401


def test_totp_flow(client, totp_secret, session_factory):
    from intellisports.models import User

    missing = client.post("/api/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert missing.json()["detail"]["code"] == "totp_required"

    # O código exato usado na ativação (pelo contador gravado): com .now(), a janela de 30 s podia virar no meio do
    # teste e gerar um código novo, válido.
    with session_factory() as session:
        counter = session.query(User).one().totp_last_counter
    code = pyotp.TOTP(totp_secret).at(counter * 30)
    # O código usado para ativar o 2FA não vale de novo.
    reused = client.post("/api/auth/login", json={"email": EMAIL, "password": PASSWORD, "totp_code": code})
    assert reused.json()["detail"]["code"] == "invalid_totp"


def test_totp_secret_is_encrypted_at_rest(client, totp_secret, session_factory):
    from intellisports.models import User

    with session_factory() as session:
        user = session.query(User).one()
        assert user.totp_secret_encrypted and totp_secret not in user.totp_secret_encrypted
