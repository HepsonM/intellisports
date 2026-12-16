"""Estatísticas por jogador em cada jogo (base do mercado de jogadores), a partir dos lotes `/fixtures?ids=` da
API-Football: o mesmo pedido traz eventos, escalações e números de cada jogador, até 20 jogos por requisição.

- **Histórico:** lido do cache em disco (`data/raw/api_football`), sem requisição. Cerca de 55% dos jogos antigos
  têm os números por jogador; os outros a fonte não tem.
- **Daqui para frente:** a tarefa `player_stats` busca, a cada 6 h, os jogos encerrados dos últimos 3 dias com código
  da API e sem números de jogador (20 por requisição, com o piso de cota do ao vivo).
"""

import gzip
import html
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.models import Match, PlayerMatchStat, as_utc
from intellisports.services.leagues import API_STATS_LEAGUES

RAW_DIR = Path(__file__).resolve().parents[2] / "data" / "raw" / "api_football"
RECENT_DAYS = 3
STATS_DAYS = 7  # ligas sem CSV: o prazo da recuperação das fotos finais
IDS_PER_CALL = 20

# campo da tabela → (bloco, chave) no registro da fonte
FIELDS: dict[str, tuple[str, str]] = {
    "minutes": ("games", "minutes"),
    "shots": ("shots", "total"),
    "shots_on": ("shots", "on"),
    "goals": ("goals", "total"),
    "assists": ("goals", "assists"),
    "fouls_committed": ("fouls", "committed"),
    "fouls_drawn": ("fouls", "drawn"),
    "yellow": ("cards", "yellow"),
    "red": ("cards", "red"),
    "tackles": ("tackles", "total"),
    "interceptions": ("tackles", "interceptions"),
    "saves": ("goals", "saves"),
    "key_passes": ("passes", "key"),
}


def _int(v: Any) -> int | None:
    try:
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def rows_from_item(item: dict[str, Any], match: Match) -> list[PlayerMatchStat]:
    """Os jogadores que entraram em campo num jogo (titulares e quem saiu do banco)."""
    teams = item.get("teams") or {}
    home_id = (teams.get("home") or {}).get("id")
    out = []
    for block in item.get("players") or []:
        team_id = (block.get("team") or {}).get("id")
        side = "home" if team_id == home_id else "away"
        for entry in block.get("players") or []:
            player = entry.get("player") or {}
            stats = (entry.get("statistics") or [{}])[0]
            games = stats.get("games") or {}
            minutes = _int(games.get("minutes"))
            if not player.get("id") or not minutes:
                continue  # não entrou em campo
            values = {field: _int((stats.get(group) or {}).get(key)) for field, (group, key) in FIELDS.items()}
            position = str(games.get("position") or "") or None
            bench = bool(games.get("substitute")) or position == "SUB"  # temporadas antigas: "SUB" = saiu do banco
            if position not in ("G", "D", "M", "F"):
                position = None
            try:
                rating = float(games["rating"]) if games.get("rating") else None
            except (TypeError, ValueError):
                rating = None
            out.append(
                PlayerMatchStat(
                    match_id=match.id,
                    player_id=int(player["id"]),
                    kickoff=as_utc(match.kickoff_utc),
                    league=match.league,
                    side=side,
                    team_api_id=team_id,
                    name=html.unescape(str(player.get("name") or ""))[:120],
                    position=position,
                    starter=not bench,
                    rating=rating,
                    **values,
                )
            )
    return out


def save_item(db: Session, match: Match, item: dict[str, Any]) -> int:
    """Grava (uma vez por jogo) os números de cada jogador. Devolve quantos jogadores gravou."""
    if db.scalar(select(PlayerMatchStat.player_id).where(PlayerMatchStat.match_id == match.id).limit(1)):
        return 0
    rows = rows_from_item(item, match)
    seen: set[int] = set()
    for row in rows:
        if row.player_id not in seen:  # a fonte às vezes repete um jogador
            db.add(row)
            seen.add(row.player_id)
    return len(seen)


def import_cache(db: Session, raw_dir: Path = RAW_DIR) -> tuple[int, int]:
    """Lê todos os lotes do cache e grava os jogos que têm código da API no banco. Devolve (jogos, jogadores)."""
    by_fixture = {
        fid: mid for mid, fid in db.execute(select(Match.id, Match.api_football_id).where(
            Match.api_football_id.is_not(None)))
    }  # fmt: skip
    done = set(db.scalars(select(PlayerMatchStat.match_id).distinct()))
    games = players = 0
    for file in sorted(raw_dir.glob("fixtures_ids_*.json.gz")):
        for item in json.loads(gzip.decompress(file.read_bytes()).decode("utf-8")):
            fid = int((item.get("fixture") or {}).get("id") or 0)
            mid = by_fixture.get(fid)
            if mid is None or mid in done or not item.get("players"):
                continue
            match = db.get(Match, mid)
            if match is None:
                continue
            n = save_item(db, match, item)
            if n:
                games, players = games + 1, players + n
                done.add(mid)
        db.commit()
    return games, players


def missing_recent(db: Session, now: datetime, days: int = RECENT_DAYS) -> list[Match]:
    have = select(PlayerMatchStat.match_id).distinct()
    return list(
        db.scalars(
            select(Match).where(
                Match.status == "finished",
                Match.api_football_id.is_not(None),
                Match.kickoff_utc >= now - timedelta(days=days),
                Match.kickoff_utc <= now - timedelta(hours=3),
                Match.id.not_in(have),
            )
        )
    )


def missing_stats(db: Session, now: datetime, days: int = STATS_DAYS) -> list[Match]:
    """Jogos das ligas sem CSV ainda sem escanteios no banco: as estatísticas vêm na mesma consulta dos jogadores."""
    return list(
        db.scalars(
            select(Match).where(
                Match.league.in_(API_STATS_LEAGUES),
                Match.status == "finished",
                Match.api_football_id.is_not(None),
                Match.home_corners.is_(None),
                Match.kickoff_utc >= now - timedelta(days=days),
                Match.kickoff_utc <= now - timedelta(hours=3),
            )
        )
    )


def fetch(db: Session, api: Any, matches: list[Match]) -> tuple[int, int]:
    """Busca na API (20 jogos por requisição, pelo cache) os jogos sem números de jogador: (jogos, jogadores)."""
    from intellisports.services import api_football_history as history  # tardia: como em `run`

    by_fixture = {m.api_football_id: m for m in matches if m.api_football_id}
    ids = sorted(by_fixture)
    games = players = 0
    for start in range(0, len(ids), IDS_PER_CALL):
        for item in api.get(f"/fixtures?ids={'-'.join(str(i) for i in ids[start : start + IDS_PER_CALL])}"):
            match = by_fixture.get(int((item.get("fixture") or {}).get("id") or 0))
            if match is not None:
                if match.league in API_STATS_LEAGUES:
                    history.fill_result(match, item)
                n = save_item(db, match, item)
                games, players = games + (1 if n else 0), players + n
        db.commit()
    return games, players


def run(db: Session, settings: Any, now: datetime) -> str:
    """Tarefa periódica: jogos encerrados dos últimos dias sem números de jogador."""
    from intellisports.services import api_football_history as history
    from intellisports.services.connections import API_FOOTBALL
    from intellisports.services.credentials import load_secret

    todo = list({m.id: m for m in [*missing_recent(db, now), *missing_stats(db, now)]}.values())
    if not todo:
        return "nada a buscar"
    api = history.CachedApi(db, load_secret(db, settings, API_FOOTBALL), RAW_DIR)
    try:
        games, players = fetch(db, api, todo)
    except history.QuotaFloorReachedError:
        return "parado no piso de cota do ao vivo"
    return f"{games} jogos, {players} jogadores ({api.requests} requisições)"
