"""Regra 1: somente banca fictícia. Qualquer valor diferente de 'paper' falha com erro explícito."""

import pytest
from pydantic import ValidationError

from intellisports.config import PAPER_MODE, RealBettingForbiddenError, Settings, assert_paper_mode


def test_paper_is_accepted():
    assert_paper_mode(PAPER_MODE)
    assert Settings(_env_file=None, betting_mode="paper").betting_mode == "paper"


def test_default_is_paper(monkeypatch):
    monkeypatch.delenv("BETTING_MODE", raising=False)
    assert Settings(_env_file=None).betting_mode == PAPER_MODE


@pytest.mark.parametrize("mode", ["real", "live", "REAL", "Paper", "PAPER", "paper ", " paper", "", "demo", "1"])
def test_anything_else_is_refused(mode):
    with pytest.raises(RealBettingForbiddenError, match="banca fictícia"):
        assert_paper_mode(mode)


@pytest.mark.parametrize("mode", ["real", "live", "paper "])
def test_settings_refuse_to_load(mode):
    # RuntimeError não é convertido em ValidationError pelo Pydantic: o erro explícito chega intacto.
    with pytest.raises(RealBettingForbiddenError, match="banca fictícia"):
        Settings(_env_file=None, betting_mode=mode)


def test_settings_refuse_env_variable(monkeypatch):
    monkeypatch.setenv("BETTING_MODE", "real")
    with pytest.raises(RealBettingForbiddenError, match="BETTING_MODE"):
        Settings(_env_file=None)


def test_wrong_type_is_validation_error():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, betting_mode=None)


def test_health_reports_paper_mode(client):
    body = client.get("/api/health").json()
    assert body["betting_mode"] == "paper"
    assert body["database"] == "ok"
