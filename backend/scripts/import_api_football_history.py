"""Baixa de uma vez o histórico da API-Football que falta no banco (árbitro; estatísticas do Brasileirão).

Uso (dentro do container):
    python scripts/import_api_football_history.py            # todas as ligas e temporadas do banco
    python scripts/import_api_football_history.py --leagues BRASILEIRAO SERIE_A
    python scripts/import_api_football_history.py --events   # também os eventos (gols, cartões, substituições)

As respostas ficam em data/raw/api_football/: rodar de novo não gasta requisição. Para sozinho antes de deixar a
cota do dia abaixo do piso do ao vivo (services/api_football_history.QUOTA_FLOOR).
"""

import argparse
import time
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from intellisports.config import get_settings
from intellisports.models import Match
from intellisports.services import api_football
from intellisports.services import api_football_history as history
from intellisports.services.connections import API_FOOTBALL
from intellisports.services.credentials import load_secret

RAW_DIR = Path(__file__).resolve().parents[1] / "data" / "raw" / "api_football"


def main() -> None:
    parser = argparse.ArgumentParser()
    main_first = ["EPL", "SERIE_A", "LA_LIGA", "BUNDESLIGA", "BRASILEIRAO"]
    rest = sorted(set(history.HISTORY_LEAGUE_IDS) - set(main_first))
    parser.add_argument("--leagues", nargs="*", default=main_first + rest)
    parser.add_argument("--events", action="store_true", help="baixa os eventos históricos de cada jogo")
    args = parser.parse_args()
    settings = get_settings()
    factory = sessionmaker(create_engine(settings.database_url.get_secret_value()))
    with factory() as db:
        key = load_secret(db, settings, API_FOOTBALL)
        api = history.CachedApi(db, key, RAW_DIR, pause=time.sleep)
        print("cota antes:", api_football.quota_left(db, datetime.now(UTC)), "| piso do ao vivo:", history.QUOTA_FLOOR)
        try:
            for league_id in args.leagues:
                seasons = sorted(
                    set(db.scalars(select(Match.season).where(Match.league == league_id, Match.status == "finished")))
                )
                index = history.cached_items(RAW_DIR) if args.events else {}
                for season in sorted(seasons, reverse=True):  # as temporadas recentes primeiro
                    r = history.import_season(db, api, league_id, season)
                    print(
                        f"{league_id} {season}: {r.listed} na API, {r.linked} pareados, {r.referees} árbitros, "
                        f"{r.stats_games} com estatísticas" + (f" | sem par: {r.unmatched}" if r.unmatched else ""),
                        flush=True,
                    )
                    if args.events:
                        games, events = history.import_events(db, api, league_id, season, index)
                        print(
                            f"  eventos: {games} jogos, {events} eventos (requisições até agora: {api.requests})",
                            flush=True,
                        )
        except history.QuotaFloorReachedError as stop:
            print(f"PARADO no piso da cota (restam {stop}); rodar de novo amanhã continua de onde parou.")
        print("requisições gastas:", api.requests, "| cota depois:", api_football.quota_left(db, datetime.now(UTC)))


if __name__ == "__main__":
    main()
