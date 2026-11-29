"""Troca a senha de um usuário quando ela foi esquecida (o sistema é local, sem envio de e-mail).

A senha nova é digitada no terminal, escondida, e nunca aparece em log nem na tela. Também encerra as sessões abertas
(refresh tokens) e zera as tentativas de login que falharam. A verificação em duas etapas (2FA) continua ligada, a
menos que se peça para desligar com --disable-2fa (quando o aplicativo autenticador também foi perdido).

Uso (no terminal do usuário, com o Compose rodando):
    docker compose exec api-dev python scripts/reset_password.py
    docker compose exec api-dev python scripts/reset_password.py --disable-2fa
"""

import argparse
import getpass
import sys
from datetime import UTC, datetime

from sqlalchemy import create_engine, delete, func, select, update
from sqlalchemy.orm import sessionmaker

from intellisports.api.auth import _MAX_PASSWORD, _MIN_PASSWORD
from intellisports.config import get_settings
from intellisports.models import LoginFailure, RefreshToken, User
from intellisports.security.passwords import hash_password


def main() -> None:
    parser = argparse.ArgumentParser(description="Troca a senha de um usuário.")
    parser.add_argument("--disable-2fa", action="store_true", help="desliga também a verificação em duas etapas")
    args = parser.parse_args()
    factory = sessionmaker(create_engine(get_settings().database_url.get_secret_value()))
    with factory() as db:
        users = list(db.scalars(select(User).order_by(User.created_at)))
        if not users:
            sys.exit("Nenhum usuário cadastrado: crie a conta pela tela de cadastro.")
        if len(users) == 1:
            user = users[0]
        else:
            email = input("E-mail da conta: ").strip().lower()
            user = next((u for u in users if u.email.lower() == email), None)
            if user is None:
                sys.exit("Nenhuma conta com esse e-mail.")
        print(f"Conta: {user.email}")
        password = getpass.getpass(f"Senha nova ({_MIN_PASSWORD} a {_MAX_PASSWORD} caracteres): ")
        if not _MIN_PASSWORD <= len(password) <= _MAX_PASSWORD:
            sys.exit(f"A senha precisa ter de {_MIN_PASSWORD} a {_MAX_PASSWORD} caracteres. Nada foi alterado.")
        if getpass.getpass("Repita a senha nova: ") != password:
            sys.exit("As senhas não conferem. Nada foi alterado.")
        user.password_hash = hash_password(password)
        if args.disable_2fa:
            user.totp_enabled = False
            user.totp_secret_encrypted = None
            user.totp_last_counter = None
        db.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC))
        )
        db.execute(delete(LoginFailure).where(func.lower(LoginFailure.email) == user.email.lower()))
        db.commit()
    print("Senha trocada. Sessões antigas encerradas." + (" 2FA desligado." if args.disable_2fa else ""))


if __name__ == "__main__":
    main()
