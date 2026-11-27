"""Acha times duplicados pela prova dos jogos e, com --apply, junta e grava os códigos que faltam.

Usa só as listas da API-Football já guardadas por `import_api_football_history.py` (nenhuma requisição): para cada
código de time da API, os jogos listados (data e placar) votam no time do banco que jogou aqueles jogos.

Uso: python scripts/find_duplicate_teams.py          (só lista)
     python scripts/find_duplicate_teams.py --apply  (junta e grava os códigos)
"""

import argparse
import gzip
import json
import re
from collections import defaultdict
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from intellisports.config import get_settings
from intellisports.models import Team
from intellisports.services import api_football_history as history
from intellisports.services import team_merge
from intellisports.services.leagues import ALL_LEAGUES

RAW_DIR = Path(__file__).resolve().parents[1] / "data" / "raw" / "api_football"
LIST_FILE = re.compile(r"^fixtures_league_(\d+)_season_(\d+)\.json\.gz$")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    country_of = {api_id: ALL_LEAGUES[code].country for code, api_id in history.HISTORY_LEAGUE_IDS.items()}
    games: dict[str, list[team_merge.ApiGame]] = defaultdict(list)
    names: dict[int, str] = {}
    for file in sorted(RAW_DIR.glob("fixtures_league_*.json.gz")):
        found = LIST_FILE.match(file.name)
        if not found or int(found.group(1)) not in country_of:
            continue
        country = country_of[int(found.group(1))]
        for g in history.parse_list(json.loads(gzip.decompress(file.read_bytes()))):
            if g.score is None:
                continue
            names[g.home_id], names[g.away_id] = g.home, g.away
            games[country].append(team_merge.ApiGame(g.kickoff_utc, g.home_id, True, g.score))
            games[country].append(team_merge.ApiGame(g.kickoff_utc, g.away_id, False, g.score))
    factory = sessionmaker(create_engine(get_settings().database_url.get_secret_value()))
    with factory() as db:
        merged = coded = 0
        for country in sorted(games):
            for d in team_merge.find(db, games[country], names, [country]):
                keep = db.get(Team, d.keep)
                drop = db.get(Team, d.drop) if d.drop else None
                if keep is None:
                    continue
                what = f"JUNTAR '{drop.name}' (id {drop.id}) em" if drop else "gravar código em"
                print(f"{country:12} API {d.api_id} '{d.name}': {what} '{keep.name}' (id {keep.id}) "
                      f"| {d.votes} jogos batem (segundo: {d.second})")  # fmt: skip
                if not args.apply:
                    continue
                if drop is None:
                    keep.api_football_id = d.api_id
                    coded += 1
                    continue
                try:
                    with db.begin_nested():
                        team_merge.merge(db, drop, keep)
                    merged += 1
                except team_merge.MergeConflictError as conflict:
                    print("   não juntado:", conflict)
        if args.apply:
            db.commit()
            print(f"juntados: {merged} | códigos gravados: {coded}")


if __name__ == "__main__":
    main()
