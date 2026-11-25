"""2FA por TOTP (aplicativo autenticador)."""

import hmac
import time

import pyotp

ISSUER = "IntelliSports.AI"
_STEP_SECONDS = 30


def new_totp_secret() -> str:
    return pyotp.random_base32()


def provisioning_uri(secret: str, email: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=ISSUER)


def verify_totp(secret: str, code: str, last_counter: int | None, now: float | None = None) -> int | None:
    """Devolve o contador aceito, ou None. Um código já usado não vale de novo."""
    current = int((time.time() if now is None else now) // _STEP_SECONDS)
    totp = pyotp.TOTP(secret)
    for counter in (current - 1, current, current + 1):
        if last_counter is not None and counter <= last_counter:
            continue
        if hmac.compare_digest(totp.at(counter * _STEP_SECONDS), code):
            return counter
    return None
