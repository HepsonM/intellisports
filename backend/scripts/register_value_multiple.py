"""Pré-registro da múltipla de valor (`services/multiples.py`, família `value`), 21/12/2026.

Sem `--register`, só mostra o protocolo. Com `--register`, grava (soma 1 no N).

    docker compose exec api-dev python scripts/register_value_multiple.py [--register]
"""

import argparse
import json
from datetime import UTC, datetime

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from intellisports.config import get_settings
from intellisports.evaluation import trials
from intellisports.models import ProtocolRegistration, User
from intellisports.services import multiples


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true", help="grava o pré-registro (sem isso, só mostra)")
    args = parser.parse_args()
    with Session(create_engine(get_settings().database_url.get_secret_value())) as db:
        user = db.scalars(select(User).order_by(User.created_at)).first()
        if user is None:
            raise SystemExit("Nenhum usuário.")
        print(json.dumps(multiples.VALUE_PROTOCOL, ensure_ascii=False, indent=2))
        if not args.register:
            print("\nNada gravado (falta --register).")
            return
        before = trials.trial_count(db, user.id)
        if not multiples.register_value(db, user.id, datetime.now(UTC)):
            print("\nJá registrado.")
            return
        reg = db.scalar(select(ProtocolRegistration).where(ProtocolRegistration.key == multiples.VALUE_KEY))
        code = reg.protocol_hash[:8] if reg is not None else "?"
        print(f"\nRegistrado (código {code}). N de tentativas: {before} → {trials.trial_count(db, user.id)}.")


if __name__ == "__main__":
    main()
