"""Tokens de sessão: JWT de acesso de curta duração e refresh token opaco."""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt

ACCESS_TOKEN_MINUTES = 15
REFRESH_TOKEN_DAYS = 14
_ALGORITHM = "HS256"
_ACCESS_TYPE = "access"


class InvalidTokenError(Exception):
    """Token de acesso ausente, expirado ou adulterado."""


def create_access_token(user_id: uuid.UUID, secret: str, now: datetime | None = None) -> str:
    issued = now or datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "type": _ACCESS_TYPE,
        "iat": issued,
        "exp": issued + timedelta(minutes=ACCESS_TOKEN_MINUTES),
    }
    return jwt.encode(payload, secret, algorithm=_ALGORITHM)


def decode_access_token(token: str, secret: str) -> uuid.UUID:
    try:
        payload = jwt.decode(token, secret, algorithms=[_ALGORITHM], options={"require": ["exp", "sub"]})
        if payload.get("type") != _ACCESS_TYPE:
            raise InvalidTokenError
        return uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, ValueError) as error:
        raise InvalidTokenError from error


def new_refresh_token() -> str:
    return secrets.token_urlsafe(32)


def hash_refresh_token(token: str) -> str:
    """O banco guarda só o hash: um vazamento da tabela não abre sessões."""
    return hashlib.sha256(token.encode()).hexdigest()
