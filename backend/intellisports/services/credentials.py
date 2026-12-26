"""Leitura das credenciais das fontes de dados para scripts e tarefas, sem nunca exibi-las.

Ordem: a credencial cifrada no banco (cadastrada pela tela Conexões) e, se não houver, a do `.env`.
O sistema é pessoal: com mais de um usuário, usa a credencial testada mais recentemente.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.config import Settings
from intellisports.models import Credential
from intellisports.security.vault import CredentialVault
from intellisports.services.connections import (
    ANTHROPIC,
    API_FOOTBALL,
    FOOTBALL_DATA_ORG,
    ODDSPAPI,
    SPORTMONKS,
    THE_ODDS_API,
)


class MissingCredentialError(RuntimeError):
    """A fonte não tem chave cadastrada nem no banco nem no .env."""


def _env_value(settings: Settings, provider: str) -> str:
    secret = {
        FOOTBALL_DATA_ORG: settings.football_data_org_token,
        THE_ODDS_API: settings.the_odds_api_key,
        ODDSPAPI: settings.oddspapi_api_key,
        API_FOOTBALL: settings.api_football_api_key,
        SPORTMONKS: settings.sportmonks_api_token,
        ANTHROPIC: settings.anthropic_api_key,
    }[provider]
    return secret.get_secret_value()


def load_secret(db: Session, settings: Settings, provider: str, user_id: uuid.UUID | None = None) -> str:
    """Devolve a chave da fonte (a do usuário, se informado). Quem chama nunca a registra em log nem a imprime."""
    query = select(Credential).where(Credential.provider == provider, Credential.ciphertext.is_not(None))
    if user_id is not None:
        query = query.where(Credential.user_id == user_id)
    row = db.scalar(query.order_by(Credential.last_tested_at.desc().nulls_last()).limit(1))
    if row is not None and row.ciphertext:
        values = CredentialVault(settings.credentials_encryption_key.get_secret_value()).decrypt(row.ciphertext)
        return next(iter(values.values()))
    value = _env_value(settings, provider)
    if not value:
        raise MissingCredentialError(f"Cadastre a chave de {provider} em Configurações > Conexões.")
    return value


def load_values(db: Session, settings: Settings, provider: str) -> dict[str, str] | None:
    """Todos os campos de uma integração com mais de um (ex.: WhatsApp: chave, instância e destino), só do cofre.
    None se não estiver cadastrada. Quem chama nunca registra os valores em log."""
    row = db.scalar(
        select(Credential)
        .where(Credential.provider == provider, Credential.ciphertext.is_not(None))
        .order_by(Credential.last_tested_at.desc().nulls_last())
        .limit(1)
    )
    if row is None or not row.ciphertext:
        return None
    values: dict[str, str] = CredentialVault(settings.credentials_encryption_key.get_secret_value()).decrypt(
        row.ciphertext
    )
    return values
