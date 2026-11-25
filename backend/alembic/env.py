"""Migrações. A URL do banco vem do ambiente (DATABASE_URL), nunca do alembic.ini."""

from logging.config import fileConfig

from sqlalchemy import create_engine, pool

from alembic import context
from intellisports.config import get_settings
from intellisports.models import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def include_object(obj: object, name: str | None, type_: str, reflected: bool, compare_to: object) -> bool:
    """Ignora objetos que existem no banco mas não nos modelos, como os índices criados pelo TimescaleDB
    nas hypertables. Sem isso, o autogenerate propõe apagá-los."""
    return not (reflected and compare_to is None and type_ == "index")


def _database_url() -> str:
    url = get_settings().database_url.get_secret_value()
    if not url:
        raise RuntimeError("Defina DATABASE_URL para rodar as migrações.")
    return url


def run_migrations_offline() -> None:
    context.configure(url=_database_url(), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(_database_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata, compare_type=True, include_object=include_object
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
