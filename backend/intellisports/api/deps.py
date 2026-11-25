"""Dependências compartilhadas das rotas."""

from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated, NoReturn

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from intellisports.config import Settings, get_settings
from intellisports.models import User
from intellisports.security.tokens import InvalidTokenError, decode_access_token
from intellisports.security.vault import CredentialVault

_bearer = HTTPBearer(auto_error=False)


def fail(http_status: int, code: str, message: str, headers: dict[str, str] | None = None) -> NoReturn:
    """Erro padrão da API: {"detail": {"code", "message"}}, com mensagem em português."""
    raise HTTPException(http_status, detail={"code": code, "message": message}, headers=headers)


@lru_cache
def get_app_settings() -> Settings:
    settings = get_settings()
    settings.assert_ready_for_web()
    return settings


@lru_cache
def _session_factory(url: str) -> sessionmaker[Session]:
    return sessionmaker(create_engine(url, pool_pre_ping=True), expire_on_commit=False)


SettingsDep = Annotated[Settings, Depends(get_app_settings)]


def get_db(settings: SettingsDep) -> Iterator[Session]:
    with _session_factory(settings.database_url.get_secret_value())() as session:
        yield session


DbDep = Annotated[Session, Depends(get_db)]


def get_vault(settings: SettingsDep) -> CredentialVault:
    return CredentialVault(settings.credentials_encryption_key.get_secret_value())


VaultDep = Annotated[CredentialVault, Depends(get_vault)]


def current_user(
    db: DbDep,
    settings: SettingsDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if credentials is None:
        fail(status.HTTP_401_UNAUTHORIZED, "not_authenticated", "Faça login para continuar.")
    try:
        user_id = decode_access_token(credentials.credentials, settings.jwt_secret.get_secret_value())
    except InvalidTokenError:
        fail(status.HTTP_401_UNAUTHORIZED, "invalid_token", "Sessão expirada. Faça login novamente.")
    user = db.get(User, user_id)
    if user is None:
        fail(status.HTTP_401_UNAUTHORIZED, "invalid_token", "Sessão expirada. Faça login novamente.")
    return user


UserDep = Annotated[User, Depends(current_user)]
