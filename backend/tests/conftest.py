import pyotp
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from intellisports.api.deps import get_app_settings, get_db
from intellisports.api.main import app
from intellisports.config import Settings
from intellisports.models import Base

EMAIL = "pessoa@exemplo.com"
PASSWORD = "uma-senha-bem-comprida"

_ENV_NAMES = (
    "BETTING_MODE",
    "FOOTBALL_DATA_ORG_TOKEN",
    "THE_ODDS_API_KEY",
    "ODDSPAPI_API_KEY",
    "ANTHROPIC_API_KEY",
)


@pytest.fixture
def settings(monkeypatch):
    for name in _ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    return Settings(
        _env_file=None,
        database_url="sqlite://",
        jwt_secret="j" * 40,
        credentials_encryption_key=Fernet.generate_key().decode(),
        cookie_secure=False,
    )


@pytest.fixture
def session_factory():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    return sessionmaker(engine, expire_on_commit=False)


@pytest.fixture
def client(settings, session_factory):
    def _db():
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_app_settings] = lambda: settings
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def auth_headers(client):
    response = client.post("/api/auth/register", json={"email": EMAIL, "password": PASSWORD, "adult_confirmed": True})
    assert response.status_code == 201
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def totp_secret(client, auth_headers):
    secret = client.post("/api/auth/2fa/setup", headers=auth_headers).json()["secret"]
    response = client.post("/api/auth/2fa/enable", headers=auth_headers, json={"code": pyotp.TOTP(secret).now()})
    assert response.status_code == 204
    return secret
