"""Cria no banco o histórico recente das competições incluídas em 15/12/2026, a partir da API-Football.

O método do usuário usa os últimos 10 jogos de cada time no mesmo mando; sem histórico, uma liga nova passaria meses
sem entrada. Ligas novas: as 3 últimas temporadas (2 nas de ano civil). Ligas que já vêm do football-data: só os jogos
que faltam da temporada atual. Copas ficam de fora: os times delas já têm os jogos das ligas.

Uso (dentro do container): python scripts/import_new_leagues.py [--leagues SCOTLAND_PREM ...]
Rodar de novo continua de onde parou; para sozinho no piso de cota do ao vivo.
"""

import argparse
import time
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from intellisports.config import get_settings
from intellisports.services import api_football
from intellisports.services import api_football_history as history
from intellisports.services.connections import API_FOOTBALL
from intellisports.services.credentials import load_secret
from intellisports.services.explore import api_season
from intellisports.services.leagues import CUPS, LIVE_ONLY_LEAGUES, RESEARCH_LEAGUES, STUDY_LEAGUES

RAW_DIR = Path(__file__).resolve().parents[1] / "data" / "raw" / "api_football"
CHOICES = [c for c in LIVE_ONLY_LEAGUES if c not in CUPS and (c not in STUDY_LEAGUES or c == "CHAMPIONSHIP")]


def seasons(code: str) -> list[int]:
    current = api_season(LIVE_ONLY_LEAGUES[code])
    if code in RESEARCH_LEAGUES:
        return [current]
    back = 2 if LIVE_ONLY_LEAGUES[code].calendar == "europe" else 1
    return list(range(current - back, current + 1))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--leagues", nargs="*", choices=CHOICES, default=CHOICES)
    args = parser.parse_args()
    settings = get_settings()
    factory = sessionmaker(create_engine(settings.database_url.get_secret_value()))
    with factory() as db:
        api = history.CachedApi(db, load_secret(db, settings, API_FOOTBALL), RAW_DIR, pause=time.sleep)
        try:
            for code in args.leagues:
                current = api_season(LIVE_ONLY_LEAGUES[code])
                for year in seasons(code):
                    created, filled, refused = history.create_season(db, api, code, year, fresh=year == current)
                    print(f"{code} {year}: {created} jogos, {filled} com estatísticas, {refused} recusados "
                          f"(requisições: {api.requests})", flush=True)  # fmt: skip
        except history.QuotaFloorReachedError as stop:
            print(f"PARADO no piso da cota (restam {stop}); rodar de novo continua de onde parou.")
        print("cota depois:", api_football.quota_left(db, datetime.now(UTC)))


if __name__ == "__main__":
    main()
