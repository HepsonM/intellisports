"""Senhas, tokens, TOTP e cofre."""

import uuid
from datetime import UTC, datetime, timedelta

import pyotp
import pytest
from cryptography.fernet import Fernet

from intellisports.security.passwords import hash_password, verify_password
from intellisports.security.tokens import (
    InvalidTokenError,
    create_access_token,
    decode_access_token,
    hash_refresh_token,
    new_refresh_token,
)
from intellisports.security.totp import verify_totp
from intellisports.security.vault import CredentialVault, VaultError, mask_secret

SECRET = "s" * 40


def test_password_hash_roundtrip():
    stored = hash_password("uma-senha-bem-comprida")
    assert stored.startswith("$argon2")
    assert verify_password(stored, "uma-senha-bem-comprida")
    assert not verify_password(stored, "outra-senha-qualquer")
    assert not verify_password("hash-invalido", "x")


def test_access_token_roundtrip():
    user_id = uuid.uuid4()
    assert decode_access_token(create_access_token(user_id, SECRET), SECRET) == user_id


def test_access_token_expires():
    old = datetime.now(UTC) - timedelta(minutes=16)
    with pytest.raises(InvalidTokenError):
        decode_access_token(create_access_token(uuid.uuid4(), SECRET, now=old), SECRET)


def test_access_token_wrong_secret():
    with pytest.raises(InvalidTokenError):
        decode_access_token(create_access_token(uuid.uuid4(), SECRET), "x" * 40)


def test_refresh_token_is_stored_as_hash():
    token = new_refresh_token()
    digest = hash_refresh_token(token)
    assert len(digest) == 64 and token not in digest


def test_totp_accepts_current_and_refuses_reuse():
    secret = pyotp.random_base32()
    now = 1_800_000_000.0
    code = pyotp.TOTP(secret).at(now)
    counter = verify_totp(secret, code, None, now=now)
    assert counter is not None
    assert verify_totp(secret, code, counter, now=now) is None


def test_totp_refuses_wrong_code():
    secret = pyotp.random_base32()
    now = 1_800_000_000.0
    valid = {pyotp.TOTP(secret).at(now + delta) for delta in (-30, 0, 30)}
    wrong = next(code for code in ("000000", "111111", "222222", "333333") if code not in valid)
    assert verify_totp(secret, wrong, None, now=now) is None


def test_vault_roundtrip_and_wrong_key():
    vault = CredentialVault(Fernet.generate_key().decode())
    token = vault.encrypt({"api_key": "chave-super-secreta-123"})
    assert "chave-super-secreta" not in token
    assert vault.decrypt(token) == {"api_key": "chave-super-secreta-123"}
    with pytest.raises(VaultError):
        CredentialVault(Fernet.generate_key().decode()).decrypt(token)


def test_vault_invalid_master_key_does_not_leak():
    with pytest.raises(VaultError) as error:
        CredentialVault("chave-errada")
    assert "chave-errada" not in str(error.value)
    assert error.value.__cause__ is None


def test_vault_repr_hides_key():
    key = Fernet.generate_key().decode()
    assert key not in repr(CredentialVault(key))


@pytest.mark.parametrize(
    "value,expected", [("abcdefghijkl1234", "****1234"), ("curta", "****"), ("12345678901", "****")]
)
def test_mask_secret(value, expected):
    assert mask_secret(value) == expected
