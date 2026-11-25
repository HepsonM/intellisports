"""Autenticação: conta inicial, login, sessão e 2FA."""

from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Cookie, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from intellisports.api.deps import DbDep, SettingsDep, UserDep, VaultDep, fail
from intellisports.config import Settings
from intellisports.models import LoginFailure, RefreshToken, User, as_utc, utcnow
from intellisports.security.passwords import burn_verification_time, hash_password, verify_password
from intellisports.security.tokens import (
    REFRESH_TOKEN_DAYS,
    create_access_token,
    hash_refresh_token,
    new_refresh_token,
)
from intellisports.security.totp import new_totp_secret, provisioning_uri, verify_totp
from intellisports.security.vault import CredentialVault

router = APIRouter(prefix="/api/auth", tags=["auth"])

REFRESH_COOKIE = "is_refresh"
MAX_LOGIN_FAILURES = 5
LOCK_WINDOW = timedelta(minutes=15)
_MIN_PASSWORD = 12
_MAX_PASSWORD = 128
_INVALID_LOGIN = "E-mail ou senha incorretos."
_INVALID_CODE = "Código de 2FA incorreto."


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=_MIN_PASSWORD, max_length=_MAX_PASSWORD)
    # Jogo responsável: o sistema é só para maiores de 18 anos.
    adult_confirmed: Literal[True]


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(max_length=_MAX_PASSWORD)
    totp_code: str | None = Field(default=None, pattern=r"^\d{6}$")


class TotpCode(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")


class DisableTotp(TotpCode):
    password: str = Field(max_length=_MAX_PASSWORD)


class AccessTokenResponse(BaseModel):
    access_token: str


class UserView(BaseModel):
    email: str
    totp_enabled: bool


def _start_session(db: Session, settings: Settings, response: Response, user: User) -> AccessTokenResponse:
    token = new_refresh_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_refresh_token(token),
            expires_at=utcnow() + timedelta(days=REFRESH_TOKEN_DAYS),
        )
    )
    db.commit()
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/api/auth",
        max_age=REFRESH_TOKEN_DAYS * 86400,
    )
    return AccessTokenResponse(access_token=create_access_token(user.id, settings.jwt_secret.get_secret_value()))


def _revoke_all(db: Session, user_id: object) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


def _record_failure(db: Session, email: str) -> None:
    db.add(LoginFailure(email=email))
    db.commit()


def _assert_not_locked(db: Session, email: str) -> None:
    since = utcnow() - LOCK_WINDOW
    failures = db.scalar(
        select(func.count())
        .select_from(LoginFailure)
        .where(LoginFailure.email == email, LoginFailure.failed_at >= since)
    )
    if failures is not None and failures >= MAX_LOGIN_FAILURES:
        fail(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "too_many_attempts",
            "Muitas tentativas. Aguarde 15 minutos e tente de novo.",
            {"Retry-After": str(int(LOCK_WINDOW.total_seconds()))},
        )


def _user_totp_ok(db: Session, vault: CredentialVault, user: User, code: str) -> bool:
    if user.totp_secret_encrypted is None:
        return False
    counter = verify_totp(vault.decrypt_text(user.totp_secret_encrypted), code, user.totp_last_counter)
    if counter is None:
        return False
    user.totp_last_counter = counter
    db.commit()
    return True


@router.get("/status")
def auth_status(db: DbDep) -> dict[str, bool]:
    """Indica se ainda falta criar a conta inicial."""
    return {"needs_setup": db.scalar(select(func.count()).select_from(User)) == 0}


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, db: DbDep, settings: SettingsDep, response: Response) -> AccessTokenResponse:
    """Só cria a primeira conta. Depois disso, o cadastro fica fechado."""
    if db.scalar(select(func.count()).select_from(User)):
        fail(status.HTTP_403_FORBIDDEN, "registration_closed", "O cadastro está fechado.")
    user = User(email=body.email.lower(), password_hash=hash_password(body.password), adult_confirmed_at=utcnow())
    db.add(user)
    db.commit()
    return _start_session(db, settings, response, user)


@router.post("/login")
def login(
    body: LoginRequest, db: DbDep, settings: SettingsDep, vault: VaultDep, response: Response
) -> AccessTokenResponse:
    email = body.email.lower()
    _assert_not_locked(db, email)
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        burn_verification_time(body.password)
    if user is None or not verify_password(user.password_hash, body.password):
        _record_failure(db, email)
        fail(status.HTTP_401_UNAUTHORIZED, "invalid_credentials", _INVALID_LOGIN)
    if user.totp_enabled:
        if body.totp_code is None:
            fail(status.HTTP_401_UNAUTHORIZED, "totp_required", "Digite o código do aplicativo autenticador.")
        if not _user_totp_ok(db, vault, user, body.totp_code):
            _record_failure(db, email)
            fail(status.HTTP_401_UNAUTHORIZED, "invalid_totp", _INVALID_CODE)
    db.execute(delete(LoginFailure).where(LoginFailure.email == email))
    return _start_session(db, settings, response, user)


@router.post("/refresh")
def refresh(
    db: DbDep,
    settings: SettingsDep,
    response: Response,
    is_refresh: Annotated[str | None, Cookie()] = None,
) -> AccessTokenResponse:
    expired = (status.HTTP_401_UNAUTHORIZED, "session_expired", "Sessão expirada. Faça login novamente.")
    if is_refresh is None:
        fail(*expired)
    stored = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(is_refresh)))
    if stored is None:
        fail(*expired)
    if stored.revoked_at is not None:
        # Token já trocado sendo reapresentado: indício de roubo, então encerra todas as sessões.
        _revoke_all(db, stored.user_id)
        db.commit()
        fail(*expired)
    if as_utc(stored.expires_at) <= utcnow():
        fail(*expired)
    user = db.get(User, stored.user_id)
    if user is None:
        fail(*expired)
    stored.revoked_at = utcnow()
    return _start_session(db, settings, response, user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(db: DbDep, response: Response, is_refresh: Annotated[str | None, Cookie()] = None) -> None:
    if is_refresh:
        db.execute(
            update(RefreshToken)
            .where(RefreshToken.token_hash == hash_refresh_token(is_refresh))
            .values(revoked_at=utcnow())
        )
        db.commit()
    response.delete_cookie(REFRESH_COOKIE, path="/api/auth")


@router.get("/me")
def me(user: UserDep) -> UserView:
    return UserView(email=user.email, totp_enabled=user.totp_enabled)


@router.post("/2fa/setup")
def totp_setup(user: UserDep, db: DbDep, vault: VaultDep) -> dict[str, str]:
    if user.totp_enabled:
        fail(status.HTTP_409_CONFLICT, "totp_already_enabled", "O 2FA já está ativo.")
    secret = new_totp_secret()
    user.totp_secret_encrypted = vault.encrypt_text(secret)
    user.totp_last_counter = None
    db.commit()
    return {"secret": secret, "uri": provisioning_uri(secret, user.email)}


@router.post("/2fa/enable", status_code=status.HTTP_204_NO_CONTENT)
def totp_enable(body: TotpCode, user: UserDep, db: DbDep, vault: VaultDep) -> None:
    if user.totp_enabled:
        fail(status.HTTP_409_CONFLICT, "totp_already_enabled", "O 2FA já está ativo.")
    if not _user_totp_ok(db, vault, user, body.code):
        fail(status.HTTP_400_BAD_REQUEST, "invalid_totp", _INVALID_CODE)
    user.totp_enabled = True
    db.commit()


@router.post("/2fa/disable", status_code=status.HTTP_204_NO_CONTENT)
def totp_disable(body: DisableTotp, user: UserDep, db: DbDep, vault: VaultDep) -> None:
    if not user.totp_enabled:
        fail(status.HTTP_409_CONFLICT, "totp_not_enabled", "O 2FA não está ativo.")
    if not verify_password(user.password_hash, body.password) or not _user_totp_ok(db, vault, user, body.code):
        fail(status.HTTP_400_BAD_REQUEST, "invalid_credentials", "Senha ou código incorretos.")
    user.totp_enabled = False
    user.totp_secret_encrypted = None
    user.totp_last_counter = None
    db.commit()
