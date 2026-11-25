"""Criptografia das credenciais guardadas no banco e mascaramento para exibição."""

import json

from cryptography.fernet import Fernet, InvalidToken

_MASK = "****"
_VISIBLE_CHARS = 4
_MIN_LENGTH_TO_REVEAL = 12


class VaultError(Exception):
    """Chave mestra inválida ou conteúdo que não pode ser decifrado."""


class CredentialVault:
    def __init__(self, master_key: str) -> None:
        try:
            self._fernet = Fernet(master_key)
        except (ValueError, TypeError):
            # Não encadeia a exceção original para a chave nunca aparecer em tracebacks.
            raise VaultError("CREDENTIALS_ENCRYPTION_KEY inválida: use uma chave Fernet.") from None

    def __repr__(self) -> str:
        return "CredentialVault(****)"

    def encrypt_text(self, value: str) -> str:
        return self._fernet.encrypt(value.encode()).decode()

    def decrypt_text(self, token: str) -> str:
        try:
            return self._fernet.decrypt(token.encode()).decode()
        except InvalidToken:
            raise VaultError("Não foi possível decifrar a credencial: a chave mestra mudou?") from None

    def encrypt(self, values: dict[str, str]) -> str:
        return self.encrypt_text(json.dumps(values))

    def decrypt(self, token: str) -> dict[str, str]:
        result: dict[str, str] = json.loads(self.decrypt_text(token))
        return result


def mask_secret(value: str) -> str:
    """Valores curtos ficam totalmente ocultos: revelar 4 caracteres seria revelar demais."""
    if len(value) < _MIN_LENGTH_TO_REVEAL:
        return _MASK
    return _MASK + value[-_VISIBLE_CHARS:]
