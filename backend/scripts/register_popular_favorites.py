"""Pré-registro a favor dos times populares (`services/popular_protocol.py`), 21/12/2026.

Baixa os arquivos de 2012/13 a 2015/16 das 8 ligas (um a cada 4 s, só os que faltam) e confere se cada time da lista
aparece neles (só nomes, sem resultado). Sem `--register`, para aí. Com `--register`, grava (soma 1 no N)
e roda uma vez.

    docker compose exec api-dev python scripts/register_popular_favorites.py [--register]
"""

import argparse
import csv
import io
import json
import time
from datetime import UTC, datetime

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from intellisports.config import get_settings
from intellisports.evaluation import trials
from intellisports.models import User
from intellisports.services import football_data_co_uk as fd
from intellisports.services import popular_protocol as study
from intellisports.services.http import get_bytes
from intellisports.services.leagues import ALL_LEAGUES

DELAY_SECONDS = 4.0  # respeito à fonte, como no importador


def download() -> None:
    for league_id in sorted(study.POPULAR):
        for season in study.OLD_SEASONS:
            path = study.csv_path(league_id, season)
            if path.exists():
                continue
            time.sleep(DELAY_SECONDS)
            data = get_bytes(fd.file_url(ALL_LEAGUES[league_id], season))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            print(f"  baixado: {path.name} ({len(data) // 1024} KB)")


def check_names() -> bool:
    """Cada time da lista aparece nos arquivos da liga, com o fechamento da Pinnacle (só cabeçalho e nomes)."""
    ok = True
    for league_id, names in sorted(study.POPULAR.items()):
        seen: set[str] = set()
        for season in study.OLD_SEASONS:
            text = fd.decode(study.csv_path(league_id, season).read_bytes())
            reader = csv.DictReader(io.StringIO(text))
            if "PSCH" not in (reader.fieldnames or []):
                print(f"  {league_id} {season}: sem fechamento da Pinnacle")
                ok = False
            seen |= {(row.get("HomeTeam") or "").strip() for row in reader}
        missing = sorted(names - seen)
        if missing:
            print(f"  {league_id}: não aparecem nos arquivos: {', '.join(missing)}")
            ok = False
    return ok


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true", help="grava o pré-registro e roda (sem isso, só confere)")
    args = parser.parse_args()
    download()
    names_ok = check_names()
    with Session(create_engine(get_settings().database_url.get_secret_value())) as db:
        user = db.scalars(select(User).order_by(User.created_at)).first()
        if user is None:
            raise SystemExit("Nenhum usuário.")
        if study.registration(db, user.id) is not None:
            print("Já registrado.")
            return
        if not args.register or not names_ok:
            print(json.dumps(study.PROTOCOL, ensure_ascii=False, indent=2))
            print("\nNada gravado." + ("" if names_ok else " Corrija os nomes antes."))
            return
        before = trials.trial_count(db, user.id)
        reg = study.register_and_run(db, user, datetime.now(UTC))
        after = trials.trial_count(db, user.id)
        print(f"Registrado (código {reg.protocol_hash[:8]}). N de tentativas: {before} → {after}.")
        print(json.dumps((reg.result or {}).get("final"), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
