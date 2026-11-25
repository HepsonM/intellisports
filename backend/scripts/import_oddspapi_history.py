"""Baixa o histórico de odds da Pinnacle (desde 13/01/2026) pela OddsPapi e grava o fechamento.

Uso (dentro do container da API):
    docker compose exec api-dev python scripts/import_oddspapi_history.py
    docker compose exec api-dev python scripts/import_oddspapi_history.py --league EPL --limit 20

Custo: 1 requisição paga por liga (lista de jogos), mais a lista de mercados na primeira vez. O histórico de cada
jogo não gasta cota, mas exige 5 s entre chamadas: ~1.500 jogos levam ~2,5 h. Jogos já baixados ficam em cache
(backend/data/raw/oddspapi/historical) e não são pedidos de novo, então o script pode ser interrompido e retomado.
A chave vem do cofre (Configurações > Conexões) e nunca é impressa.
"""

import argparse
import sys
import time
from datetime import UTC, datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from intellisports.config import get_settings
from intellisports.services import collection, oddspapi
from intellisports.services.credentials import MissingCredentialError, load_secret
from intellisports.services.leagues import LEAGUES

RAW_DIR = collection.ODDSPAPI_DIR


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--league", choices=sorted(oddspapi.TOURNAMENTS), action="append", help="padrão: as 5 ligas")
    parser.add_argument("--limit", type=int, help="máximo de downloads novos por liga (teste)")
    args = parser.parse_args()
    leagues = [LEAGUES[league_id] for league_id in (args.league or list(oddspapi.TOURNAMENTS))]

    settings = get_settings()
    engine = create_engine(settings.database_url.get_secret_value())
    with Session(engine) as db:
        try:
            api_key = load_secret(db, settings, oddspapi.SOURCE)
        except MissingCredentialError as error:
            print(error, file=sys.stderr)
            return 1
    try:
        needed = len(leagues) + 1  # no máximo: a lista de cada liga e a de mercados, quando não estão em disco
        used, limit = oddspapi.ensure_quota(api_key, needed)
        reserve = oddspapi.QUOTA_RESERVE
        print(f"Cota da OddsPapi: {used} de {limit} usadas; este import usa {needed} (reserva: {reserve}).")
        ah = collection.oddspapi_ah_lines(api_key)
        cache = oddspapi.HistoryCache(RAW_DIR / "historical")
        for index, league in enumerate(leagues):
            if index:
                time.sleep(oddspapi.SECONDS_BETWEEN_OTHER_CALLS)
            with Session(engine) as db:
                s = oddspapi.import_league(
                    db,
                    league,
                    api_key,
                    cache,
                    ah,
                    time.sleep,
                    datetime.now(UTC),
                    progress=print,
                    limit=args.limit,
                    fixtures_body=collection.oddspapi_fixtures_loader(api_key),
                )
            print(
                f"{league.name}: {s.fixtures} jogos encerrados desde 13/01/2026, {s.linked} pareados "
                f"({s.downloaded} baixados, {s.cached} do cache, {s.without_history} sem histórico). "
                f"Fechamento: 1X2 {s.with_closing['1x2']}, mais/menos {s.with_closing['ou']}, "
                f"handicap {s.with_closing['ah']}."
            )
            if s.unmatched_teams:
                print(f"  times sem par: {', '.join(s.unmatched_teams)}")
            if s.unlinked_fixtures:
                print(f"  jogos sem par no banco: {s.unlinked_fixtures}")
        used, limit = oddspapi.quota(api_key)
        print(f"Cota ao final: {used} de {limit}.")
    except oddspapi.OddsPapiError as error:
        print(f"Falha na OddsPapi: {error.code}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
