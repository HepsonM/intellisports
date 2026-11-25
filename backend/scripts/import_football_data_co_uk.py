"""Baixa (devagar, com cache) e importa os CSVs do football-data.co.uk das 5 ligas.

Uso (dentro do container da API, que já tem DATABASE_URL):
    docker compose exec api-dev python scripts/import_football_data_co_uk.py
    docker compose exec api-dev python scripts/import_football_data_co_uk.py --league EPL --refresh

Temporadas encerradas já baixadas não são baixadas de novo; a temporada atual só com --refresh.
"""

import argparse
import hashlib
import sys
import time
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from intellisports.config import get_settings
from intellisports.models import DataImport
from intellisports.services import football_data_co_uk as fd
from intellisports.services.data_import import store
from intellisports.services.http import HttpNetworkError, HttpStatusError, get_bytes
from intellisports.services.leagues import (
    ALL_LEAGUES,
    LEAGUES,
    RESEARCH_LEAGUES,
    League,
    is_current_season,
    seasons_for,
)

RAW_DIR = Path(__file__).resolve().parents[1] / "data" / "raw" / "football-data-co-uk"
DELAY_SECONDS = 4.0  # respeito à fonte: uma requisição a cada 4 segundos


def _cache_path(league: League, season: str) -> Path:
    if league.calendar == "year":
        return RAW_DIR / f"{league.football_data_co_uk}.csv"
    return RAW_DIR / f"{league.football_data_co_uk}_{season.replace('/', '')[2:]}.csv"


def _fetch(league: League, season: str, refresh: bool, downloaded: set[Path]) -> bytes:
    path = _cache_path(league, season)
    if path in downloaded or (path.exists() and not (refresh and is_current_season(league, season))):
        return path.read_bytes()
    time.sleep(DELAY_SECONDS)
    data = get_bytes(fd.file_url(league, season))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    downloaded.add(path)
    print(f"  baixado: {path.name} ({len(data) // 1024} KB)")
    return data


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--league", choices=sorted(ALL_LEAGUES), action="append", help="padrão: as 5 ligas")
    parser.add_argument("--research", action="store_true", help="importa as ligas só de pesquisa (RESEARCH_LEAGUES)")
    parser.add_argument("--refresh", action="store_true", help="baixa de novo a temporada atual")
    parser.add_argument("--force", action="store_true", help="regrava mesmo arquivos idênticos ao último importado")
    args = parser.parse_args()

    url = get_settings().database_url.get_secret_value()
    if not url:
        print("Defina DATABASE_URL.", file=sys.stderr)
        return 1
    engine = create_engine(url)
    downloaded: set[Path] = set()
    failures = 0
    default = list(RESEARCH_LEAGUES) if args.research else list(LEAGUES)
    for league_id in args.league or default:
        league = ALL_LEAGUES[league_id]
        print(f"{league.name}:")
        for season in seasons_for(league):
            try:
                raw = _fetch(league, season, args.refresh, downloaded)
            except (HttpNetworkError, HttpStatusError) as error:
                print(f"  {season}: falha no download ({type(error).__name__} {getattr(error, 'status', '')})")
                failures += 1
                continue
            with Session(engine) as db:
                last = db.scalar(
                    select(DataImport.file_sha256)
                    .where(DataImport.source == fd.SOURCE, DataImport.league == league.id, DataImport.season == season)
                    .order_by(DataImport.imported_at.desc())
                    .limit(1)
                )
            if last == hashlib.sha256(raw).hexdigest() and not args.force:
                # Arquivo idêntico ao último importado: regravar só gastaria tempo (e descomprimiria as odds antigas).
                print(f"  {season}: sem mudanças")
                continue
            parsed = fd.parse_csv(fd.decode(raw), league, season)
            if not parsed.matches:
                print(f"  {season}: nenhum jogo no arquivo")
                continue
            with Session(engine) as db:
                summary = store(db, league, season, parsed, raw)
            print(
                f"  {season}: {summary.matches} jogos ({summary.new_matches} novos), "
                f"{summary.quotes} odds, {summary.skipped_rows} linhas puladas"
            )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
