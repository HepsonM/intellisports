"""Configurações > Conexões: cadastro mascarado e teste das fontes de dados."""

import logging
from datetime import datetime

from fastapi import APIRouter, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.api.deps import DbDep, SettingsDep, UserDep, VaultDep, fail
from intellisports.config import Settings
from intellisports.models import Credential, User, as_utc, utcnow
from intellisports.security.vault import mask_secret
from intellisports.services import connections as svc
from intellisports.services.connections import ANTHROPIC, FOOTBALL_DATA_ORG, ODDSPAPI, PROVIDERS, THE_ODDS_API, Provider
from intellisports.services.onboarding import CURRENT_PHASE

router = APIRouter(prefix="/api/connections", tags=["connections"])
logger = logging.getLogger(__name__)


class ConnectionView(BaseModel):
    provider: str
    name: str
    description: str
    fields: list[str]
    available: bool
    available_phase: int
    testable: bool
    status: str
    source: str | None
    masked: dict[str, str]
    last_tested_at: datetime | None
    last_error_code: str | None
    notice: str | None


class SaveRequest(BaseModel):
    values: dict[str, str]


class TestResponse(BaseModel):
    ok: bool
    code: str
    message: str
    facts: dict[str, str]
    connection: ConnectionView


def _find(db: Session, user: User, provider_id: str) -> Credential | None:
    return db.scalar(select(Credential).where(Credential.user_id == user.id, Credential.provider == provider_id))


def _env_values(settings: Settings, provider_id: str) -> dict[str, str] | None:
    env = {
        FOOTBALL_DATA_ORG: ("api_token", settings.football_data_org_token),
        THE_ODDS_API: ("api_key", settings.the_odds_api_key),
        ODDSPAPI: ("api_key", settings.oddspapi_api_key),
        ANTHROPIC: ("api_key", settings.anthropic_api_key),
    }.get(provider_id)
    if env is None or not env[1].get_secret_value():
        return None
    return {env[0]: env[1].get_secret_value()}


def _masked(values: dict[str, str]) -> dict[str, str]:
    return {name: mask_secret(value) for name, value in values.items()}


def _view(provider: Provider, row: Credential | None, settings: Settings) -> ConnectionView:
    env = _env_values(settings, provider.id)
    stored = row is not None and row.ciphertext is not None
    source = "database" if stored else ("env" if env else None)
    if source is None:
        current_status = svc.STATUS_NOT_CONFIGURED
    else:
        current_status = row.status if row is not None else svc.STATUS_NOT_TESTED
    masked = row.masked if stored and row is not None else (_masked(env) if env else {})
    return ConnectionView(
        provider=provider.id,
        name=provider.name,
        description=provider.description,
        fields=list(provider.fields),
        available=provider.available_phase <= CURRENT_PHASE,
        available_phase=provider.available_phase,
        testable=provider.testable,
        status=current_status,
        source=source,
        masked=masked,
        last_tested_at=as_utc(row.last_tested_at) if row is not None and row.last_tested_at else None,
        last_error_code=row.last_error_code if source and row is not None else None,
        notice=provider.notice,
    )


def _provider(provider_id: str, require_available: bool = True) -> Provider:
    provider = PROVIDERS.get(provider_id)
    if provider is None:
        fail(status.HTTP_404_NOT_FOUND, "unknown_provider", "Integração desconhecida.")
    if require_available and provider.available_phase > CURRENT_PHASE:
        fail(status.HTTP_409_CONFLICT, "not_available", f"Esta integração chega na Fase {provider.available_phase}.")
    return provider


@router.get("")
def list_connections(user: UserDep, db: DbDep, settings: SettingsDep) -> list[ConnectionView]:
    return [_view(provider, _find(db, user, provider.id), settings) for provider in PROVIDERS.values()]


@router.put("/{provider_id}")
def save_connection(
    provider_id: str, body: SaveRequest, user: UserDep, db: DbDep, settings: SettingsDep, vault: VaultDep
) -> ConnectionView:
    provider = _provider(provider_id)
    values = {name: value.strip() for name, value in body.values.items()}
    try:
        svc.validate_fields(provider, values)
    except ValueError as error:
        fail(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_fields", str(error))
    row = _find(db, user, provider.id) or Credential(user_id=user.id, provider=provider.id)
    row.ciphertext = vault.encrypt(values)
    row.masked = _masked(values)
    row.status = svc.STATUS_NOT_TESTED
    row.last_tested_at = None
    row.last_error_code = None
    db.add(row)
    db.commit()
    logger.info("credencial salva", extra={"provider": provider.id, "user_id": str(user.id)})
    return _view(provider, row, settings)


@router.post("/{provider_id}/test")
def test_connection(provider_id: str, user: UserDep, db: DbDep, settings: SettingsDep, vault: VaultDep) -> TestResponse:
    provider = _provider(provider_id)
    if not provider.testable:
        fail(status.HTTP_409_CONFLICT, "not_testable", provider.notice or "Esta integração ainda não tem teste.")
    row = _find(db, user, provider.id)
    values = vault.decrypt(row.ciphertext) if row is not None and row.ciphertext else _env_values(settings, provider.id)
    if values is None:
        fail(status.HTTP_409_CONFLICT, "not_configured", "Cadastre a chave antes de testar.")

    result = svc.run_test(provider.id, values)

    if row is None:
        row = Credential(user_id=user.id, provider=provider.id, ciphertext=None, masked={})
        db.add(row)
    row.status = svc.STATUS_CONNECTED if result.ok else svc.STATUS_ERROR
    row.last_tested_at = utcnow()
    row.last_error_code = None if result.ok else result.code
    db.commit()
    logger.info("conexão testada", extra={"provider": provider.id, "result": result.code, "user_id": str(user.id)})
    return TestResponse(
        ok=result.ok,
        code=result.code,
        message=result.message,
        facts=result.facts,
        connection=_view(provider, row, settings),
    )


@router.delete("/{provider_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_connection(provider_id: str, user: UserDep, db: DbDep) -> None:
    provider = _provider(provider_id, require_available=False)
    row = _find(db, user, provider.id)
    if row is not None:
        db.delete(row)
        db.commit()
    logger.info("credencial removida", extra={"provider": provider.id, "user_id": str(user.id)})
