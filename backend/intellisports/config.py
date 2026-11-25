"""Configuração do sistema, lida do ambiente e do arquivo .env na raiz do projeto."""

from pathlib import Path

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
PAPER_MODE = "paper"
MIN_JWT_SECRET_LENGTH = 32


class RealBettingForbiddenError(RuntimeError):
    """Tentativa de operar fora da banca fictícia."""


class MissingConfigurationError(RuntimeError):
    """Variável obrigatória para subir a aplicação web está ausente ou é fraca."""


def assert_paper_mode(mode: str) -> None:
    """Falha, de forma explícita, para qualquer modo diferente de 'paper'.

    A comparação é exata (sem strip nem lower): um valor "quase certo" também é recusado, para não haver
    dúvida sobre o que está configurado.
    """
    if mode != PAPER_MODE:
        raise RealBettingForbiddenError(
            f"BETTING_MODE={mode!r} recusado: o IntelliSports.AI opera somente com banca fictícia ('paper'). "
            "Apostas reais estão proibidas no Brasil desde a MP 1.394/2026 e não fazem parte deste sistema."
        )


class Settings(BaseSettings):
    # utf-8-sig aceita .env salvo com BOM, comum em editores e no PowerShell no Windows.
    model_config = SettingsConfigDict(env_file=ENV_FILE, env_file_encoding="utf-8-sig", extra="ignore")

    betting_mode: str = PAPER_MODE

    database_url: SecretStr = SecretStr("")
    redis_url: SecretStr = SecretStr("")
    jwt_secret: SecretStr = SecretStr("")
    credentials_encryption_key: SecretStr = SecretStr("")
    # Fica True em produção (HTTPS). Só o perfil dev do Docker Compose define False.
    cookie_secure: bool = True

    # Alternativas ao cadastro pela interface (que tem prioridade).
    football_data_org_token: SecretStr = SecretStr("")
    the_odds_api_key: SecretStr = SecretStr("")
    oddspapi_api_key: SecretStr = SecretStr("")
    api_football_api_key: SecretStr = SecretStr("")
    sportmonks_api_token: SecretStr = SecretStr("")
    anthropic_api_key: SecretStr = SecretStr("")

    @field_validator("betting_mode")
    @classmethod
    def _only_paper(cls, value: str) -> str:
        assert_paper_mode(value)
        return value

    def assert_ready_for_web(self) -> None:
        """A aplicação web não sobe sem banco e sem os segredos de autenticação."""
        missing = [
            name
            for name, value in (
                ("DATABASE_URL", self.database_url),
                ("JWT_SECRET", self.jwt_secret),
                ("CREDENTIALS_ENCRYPTION_KEY", self.credentials_encryption_key),
            )
            if not value.get_secret_value()
        ]
        if missing:
            raise MissingConfigurationError(f"Variáveis obrigatórias ausentes: {', '.join(missing)}.")
        if len(self.jwt_secret.get_secret_value()) < MIN_JWT_SECRET_LENGTH:
            raise MissingConfigurationError(f"JWT_SECRET precisa ter ao menos {MIN_JWT_SECRET_LENGTH} caracteres.")


def get_settings() -> Settings:
    return Settings()
