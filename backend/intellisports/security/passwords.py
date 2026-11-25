"""Hash de senhas com Argon2."""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_hasher = PasswordHasher()
_DUMMY_HASH = _hasher.hash("senha-ficticia-para-igualar-o-tempo-de-resposta")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def burn_verification_time(password: str) -> None:
    """Gasta o mesmo tempo de uma verificação real, para não revelar quais e-mails existem."""
    verify_password(_DUMMY_HASH, password)
