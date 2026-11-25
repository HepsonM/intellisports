"""Explora o que o plano Pro da API-Football entrega, sem gravar nada no banco (~12 requisições).

Uso (dentro do container da API):
    docker compose exec api-dev python scripts/check_api_football_pro.py

A chave vem do cofre e nunca é impressa. Mostra: ids e temporada atual das competições acompanhadas, se a consulta de
vários jogos (`ids=`) traz estatísticas e eventos, quais casas aparecem nas odds pré-jogo de um jogo e o que vem nas
odds ao vivo.
"""

import sys
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from intellisports.config import get_settings
from intellisports.services.connections import API_FOOTBALL
from intellisports.services.credentials import MissingCredentialError, load_secret
from intellisports.services.http import get_json

BASE = "https://v3.football.api-sports.io"
CANDIDATES = {
    39: "Premier League",
    135: "Serie A",
    140: "La Liga",
    78: "Bundesliga",
    71: "Brasileirão",
    2: "Champions League",
    3: "Europa League",
    40: "Championship",
    73: "Copa do Brasil",
    13: "Libertadores",
    72: "Série B",
}


def get(key: str, path: str) -> tuple[Any, dict[str, str]]:
    response = get_json(f"{BASE}{path}", headers={"x-apisports-key": key})
    body = response.body if isinstance(response.body, dict) else {}
    if response.status != 200 or body.get("errors"):
        print(f"  {path}: HTTP {response.status} {body.get('errors')}")
    return body.get("response") or [], response.headers


def main() -> int:
    settings = get_settings()
    with Session(create_engine(settings.database_url.get_secret_value())) as db:
        try:
            key = load_secret(db, settings, API_FOOTBALL)
        except MissingCredentialError as error:
            print(error, file=sys.stderr)
            return 1

    print("Competições (id, nome na fonte, país, temporada atual, cobertura de estatísticas/eventos/odds):")
    leagues, _ = get(key, "/leagues?current=true")
    current = {int(item["league"]["id"]): item for item in leagues if isinstance(item, dict)}
    for league_id, label in CANDIDATES.items():
        item = current.get(league_id)
        if item is None:
            print(f"  {league_id} {label}: sem temporada atual na fonte")
            continue
        season = next((s for s in item.get("seasons") or [] if s.get("current")), {})
        cov = season.get("coverage") or {}
        fx = cov.get("fixtures") or {}
        print(
            f"  {league_id} {label}: '{item['league']['name']}' ({item['country']['name']}), temporada "
            f"{season.get('year')} {season.get('start')}→{season.get('end')}; estatísticas "
            f"{fx.get('statistics_fixtures')}, eventos {fx.get('events')}, escalações {fx.get('lineups')}, "
            f"odds {cov.get('odds')}"
        )

    today = datetime.now(UTC).date()
    sample: list[dict[str, Any]] = []
    for offset in range(0, 4):
        day = today + timedelta(days=offset)
        fixtures, _ = get(key, f"/fixtures?date={day}")
        ours = [f for f in fixtures if int(f["league"]["id"]) in CANDIDATES]
        counts = Counter(CANDIDATES[int(f["league"]["id"])] for f in ours)
        print(f"\nJogos em {day} (UTC): {len(fixtures)} no mundo, {len(ours)} nas competições: {dict(counts)}")
        sample.extend(ours)
        if len(sample) >= 3:
            break

    finished, _ = get(key, f"/fixtures?date={today - timedelta(days=1)}")
    done = [f for f in finished if int(f["league"]["id"]) in CANDIDATES and f["fixture"]["status"]["short"] == "FT"]
    if len(done) >= 2:
        ids = "-".join(str(f["fixture"]["id"]) for f in done[:3])
        items, headers = get(key, f"/fixtures?ids={ids}")
        print(f"\nConsulta de vários jogos (ids=, {len(items)} jogos encerrados ontem):")
        for it in items:
            stats = it.get("statistics") or []
            types = sorted({s.get("type") for block in stats for s in block.get("statistics") or []})
            print(
                f"  {it['teams']['home']['name']} x {it['teams']['away']['name']}: "
                f"{len(it.get('events') or [])} eventos, {len(stats)} blocos de estatística, "
                f"{len(it.get('players') or [])} blocos de jogadores; tipos: {types}"
            )
        print(f"  Limite por minuto restante: {headers.get('x-ratelimit-remaining')}")

    upcoming = [f for f in sample if f["fixture"]["status"]["short"] == "NS"]
    if upcoming:
        fx = upcoming[0]
        odds, _ = get(key, f"/odds?fixture={fx['fixture']['id']}")
        print(f"\nOdds pré-jogo de {fx['teams']['home']['name']} x {fx['teams']['away']['name']}:")
        for block in odds:
            books = block.get("bookmakers") or []
            print(f"  {len(books)} casas: {', '.join(sorted(b['name'] for b in books))}")
            for b in books[:1]:
                print(f"  mercados da primeira casa: {sorted({bet['name'] for bet in b.get('bets') or []})[:15]}")
            print(f"  atualizado em: {block.get('update')}")

    live, _ = get(key, "/odds/live")
    print(f"\nOdds ao vivo: {len(live)} jogos")
    for block in live[:1]:
        print(f"  campos: {sorted(block.keys())}")
        print(f"  status: {block.get('status')}; mercados: {len(block.get('odds') or [])}")
        names = sorted({o.get("name") for o in block.get("odds") or []})[:12]
        print(f"  exemplos de mercado: {names}")
    books, _ = get(key, "/odds/live/bets")
    print(f"  tipos de mercado ao vivo na fonte: {len(books)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
