"""Atualiza o calendário da temporada atual das 5 ligas pelo football-data.org (5 requisições).

Uso (dentro do container da API):
    docker compose exec api-dev python scripts/sync_football_data_org.py

O token vem do cofre (Configurações > Conexões) ou do .env. Ele nunca é impresso.
"""

import sys
import time

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from intellisports.config import get_settings
from intellisports.services import football_data_org as fdorg
from intellisports.services.credentials import MissingCredentialError, load_secret
from intellisports.services.leagues import LEAGUES


def main() -> int:
    settings = get_settings()
    engine = create_engine(settings.database_url.get_secret_value())
    with Session(engine) as db:
        try:
            token = load_secret(db, settings, fdorg.SOURCE)
        except MissingCredentialError as error:
            print(error, file=sys.stderr)
            return 1
        try:
            summaries = fdorg.sync_all(db, LEAGUES.values(), token, time.sleep)
        except fdorg.FootballDataOrgError as error:
            print(f"Falha no football-data.org: {error.code}", file=sys.stderr)
            return 1
    for s in summaries:
        line = f"{LEAGUES[s.league].name} {s.season}: {s.fixtures} jogos ({s.created} novos, {s.updated} atualizados)"
        if s.unmatched_teams:
            line += f"; times sem par: {', '.join(s.unmatched_teams)}"
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
