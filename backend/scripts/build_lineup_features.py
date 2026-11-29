"""Desfalques de cada jogo a partir das escalações guardadas no cache da API-Football (sem requisição nenhuma).

Titular habitual = começou jogando em pelo menos 4 dos 5 últimos jogos do time no nosso histórico (antes deste jogo).
Desfalques = titulares habituais fora da escalação inicial deste jogo. Só o que se sabia ~1 h antes do apito (a
escalação sai nesse horário); os resultados não são lidos aqui.

Uso (dentro do container):
    python scripts/build_lineup_features.py   # grava data/lineup_features.json.gz
"""

import gzip
import json
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from intellisports.config import get_settings
from intellisports.models import Match

RAW_DIR = Path(__file__).resolve().parents[1] / "data" / "raw" / "api_football"
OUT = Path(__file__).resolve().parents[1] / "data" / "lineup_features.json.gz"
WINDOW, REGULAR = 5, 4


def main() -> None:
    games: dict[int, tuple[datetime, int, int, dict[int, set[int]]]] = {}
    for file in sorted(RAW_DIR.glob("fixtures_ids_*.json.gz")):
        for item in json.loads(gzip.decompress(file.read_bytes()).decode("utf-8")):
            fid = int((item.get("fixture") or {}).get("id") or 0)
            lineups = item.get("lineups") or []
            xi = {
                int(block["team"]["id"]): {
                    int(p["player"]["id"]) for p in block.get("startXI") or [] if p["player"].get("id")
                }
                for block in lineups
                if (block.get("team") or {}).get("id")
            }  # fmt: skip
            teams = item.get("teams") or {}
            home, away = (teams.get("home") or {}).get("id"), (teams.get("away") or {}).get("id")
            if fid and home in xi and away in xi and all(len(v) >= 10 for v in xi.values()):
                games[fid] = (datetime.fromisoformat(item["fixture"]["date"]), int(home), int(away), xi)
    print("jogos com as duas escalações:", len(games), flush=True)
    factory = sessionmaker(create_engine(get_settings().database_url.get_secret_value()))
    with factory() as db:
        by_fixture = {
            fid: (mid, league)
            for mid, fid, league in db.execute(
                select(Match.id, Match.api_football_id, Match.league).where(Match.api_football_id.is_not(None))
            )
        }
    history: dict[int, deque[set[int]]] = defaultdict(lambda: deque(maxlen=WINDOW))
    out: dict[int, list[int]] = {}
    for fid, (_, home, away, xi) in sorted(games.items(), key=lambda kv: kv[1][0]):
        if fid not in by_fixture:
            continue
        row: list[int] = []
        for team in (home, away):
            players, past = xi[team], history[team]
            if len(past) == WINDOW:
                counts: dict[int, int] = defaultdict(int)
                for lineup in past:
                    for p in lineup:
                        counts[p] += 1
                regulars = {p for p, c in counts.items() if c >= REGULAR}
                row.append(len(regulars - players))
        if len(row) == 2:  # [desfalques do mandante, do visitante]
            out[by_fixture[fid][0]] = row
        for team, players in xi.items():
            history[team].append(players)
    OUT.write_bytes(gzip.compress(json.dumps(out).encode("utf-8")))
    gaps = [abs(a - b) for a, b in out.values()]
    print(f"jogos com desfalques calculados: {len(out)}; diferença ≥ 2 em {sum(g >= 2 for g in gaps)}", flush=True)


if __name__ == "__main__":
    main()
