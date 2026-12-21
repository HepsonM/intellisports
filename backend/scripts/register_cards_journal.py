"""Pré-registro do Diário de cartões (`services/cards_journal_protocol.py`), preparado em 21/12/2026.

Sem `--register`, só mostra o protocolo com a calibração que ficaria congelada. Com `--register`, grava (soma 1 no N).

    docker compose exec api-dev python scripts/register_cards_journal.py [--register]
"""

import argparse
import json
from datetime import UTC, datetime

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from intellisports.config import get_settings
from intellisports.evaluation import trials
from intellisports.models import User
from intellisports.services import cards_journal_protocol as study


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true", help="grava o pré-registro (sem isso, só mostra)")
    args = parser.parse_args()
    with Session(create_engine(get_settings().database_url.get_secret_value())) as db:
        user = db.scalars(select(User).order_by(User.created_at)).first()
        if user is None:
            raise SystemExit("Nenhum usuário.")
        print(json.dumps(study.build_protocol(db), ensure_ascii=False, indent=2))
        if study.registration(db) is not None:
            print("\nJá registrado.")
            return
        if not args.register:
            print("\nNada gravado (falta --register).")
            return
        before = trials.trial_count(db, user.id)
        study.register(db, user.id, datetime.now(UTC))
        reg = study.registration(db)
        code = reg.protocol_hash[:8] if reg is not None else "?"
        print(f"\nRegistrado (código {code}). N de tentativas: {before} → {trials.trial_count(db, user.id)}.")


if __name__ == "__main__":
    main()
