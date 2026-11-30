"""Configuração obrigatória para subir a web e logs sem dados sensíveis."""

import json
import logging

import pytest

from intellisports.config import MissingConfigurationError, Settings
from intellisports.logging_config import JsonFormatter


def test_web_requires_secrets(monkeypatch):
    for name in ("DATABASE_URL", "JWT_SECRET", "CREDENTIALS_ENCRYPTION_KEY"):
        monkeypatch.delenv(name, raising=False)  # dentro do container elas existem
    with pytest.raises(MissingConfigurationError, match="DATABASE_URL"):
        Settings(_env_file=None).assert_ready_for_web()


def test_web_requires_long_jwt_secret():
    settings = Settings(_env_file=None, database_url="sqlite://", jwt_secret="curto", credentials_encryption_key="x")
    with pytest.raises(MissingConfigurationError, match="32"):
        settings.assert_ready_for_web()


def test_secrets_hidden_in_repr():
    settings = Settings(_env_file=None, the_odds_api_key="chave-secreta-de-teste-123")
    assert "chave-secreta" not in repr(settings)


def test_json_log_only_allowlisted_fields_and_no_exception_text():
    record = logging.LogRecord("t", logging.ERROR, __file__, 1, "falhou", None, None)
    record.provider = "the_odds_api"
    record.api_key = "nao-pode-aparecer"
    try:
        raise ValueError("mensagem-com-segredo")
    except ValueError:
        import sys

        record.exc_info = sys.exc_info()
    line = JsonFormatter().format(record)
    entry = json.loads(line)
    assert entry["provider"] == "the_odds_api" and entry["exception"] == "ValueError"
    assert "nao-pode-aparecer" not in line and "mensagem-com-segredo" not in line
