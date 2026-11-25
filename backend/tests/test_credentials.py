import uuid
from datetime import UTC, datetime

import pytest

from intellisports.models import Credential, User
from intellisports.security.vault import CredentialVault
from intellisports.services.credentials import MissingCredentialError, load_secret


def _user(db) -> User:
    user = User(email=f"{uuid.uuid4().hex}@exemplo.com", password_hash="x", adult_confirmed_at=datetime.now(UTC))
    db.add(user)
    db.flush()
    return user


def test_reads_vault_first(settings, session_factory):
    vault = CredentialVault(settings.credentials_encryption_key.get_secret_value())
    with session_factory() as db:
        user = _user(db)
        db.add(
            Credential(
                user_id=user.id,
                provider="football_data_org",
                ciphertext=vault.encrypt({"api_token": "do-cofre-1234567890"}),  # gitleaks:allow (valor falso de teste)
                masked={},
                status="connected",
            )
        )
        db.commit()
        assert load_secret(db, settings, "football_data_org") == "do-cofre-1234567890"
        assert load_secret(db, settings, "football_data_org", user.id) == "do-cofre-1234567890"
        with pytest.raises(MissingCredentialError):
            load_secret(db, settings, "football_data_org", uuid.uuid4())


def test_falls_back_to_env(settings, session_factory):
    env = settings.model_copy(update={"the_odds_api_key": type(settings.the_odds_api_key)("do-env-123456789")})
    with session_factory() as db:
        assert load_secret(db, env, "the_odds_api") == "do-env-123456789"
        with pytest.raises(MissingCredentialError):
            load_secret(db, settings, "oddspapi")
