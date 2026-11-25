"""Explora o que a Sportmonks entrega no plano do usuário, sem gravar nada no banco.

Uso (dentro do container da API):
    docker compose exec api-dev python scripts/check_sportmonks.py

Custo: ~5 requisições do limite por hora (3.000 no plano grátis). O token vem do cofre (Configurações > Conexões)
e vai no cabeçalho; nunca é impresso. Mostra, para um jogo ao vivo ou o último encerrado das ligas do plano:
estatísticas por time (inclui ataques perigosos?), eventos, escalação com dados por jogador, "trends" (evolução no
jogo), Pressure Index e xG. Complementos pagos que o plano não tem aparecem como "sem acesso".
"""

import sys
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from intellisports.config import get_settings
from intellisports.services.connections import SPORTMONKS
from intellisports.services.credentials import MissingCredentialError, load_secret
from intellisports.services.http import HttpNetworkError, get_json

BASE = "https://api.sportmonks.com/v3/football"
BASE_INCLUDES = "participants;scores;state;statistics.type;events.type;lineups.details.type"
EXTRA_INCLUDES = {
    "trends (evolução no jogo)": "trends.type",
    "Pressure Index (complemento)": "pressure",
    "xG por time (complemento)": "xGFixture.type",
}


def get(token: str, path: str) -> tuple[int, Any]:
    try:
        response = get_json(f"{BASE}{path}", headers={"Authorization": token})
    except HttpNetworkError:
        return 0, None
    return response.status, response.body


def data_of(body: Any) -> Any:
    return body.get("data") if isinstance(body, dict) else None


def type_name(item: dict[str, Any]) -> str:
    t = item.get("type")
    return str(t.get("name")) if isinstance(t, dict) else str(item.get("type_id"))


def pick_fixture(token: str) -> tuple[int, str] | None:
    status, body = get(token, "/livescores/inplay?include=participants")
    live = data_of(body) if status == 200 else None
    if live:
        return int(live[0]["id"]), f"AO VIVO: {live[0].get('name')}"
    today = datetime.now(UTC).date()
    start = today - timedelta(days=10)
    status, body = get(token, f"/fixtures/between/{start}/{today}?per_page=50&order=desc")
    fixtures = data_of(body) if status == 200 else None
    finished = [f for f in fixtures or [] if f.get("result_info")]
    if not finished:
        return None
    last = max(finished, key=lambda f: f.get("starting_at_timestamp") or 0)
    return int(last["id"]), f"ENCERRADO: {last.get('name')} ({last.get('starting_at')} UTC)"


def main() -> int:
    settings = get_settings()
    with Session(create_engine(settings.database_url.get_secret_value())) as db:
        try:
            token = load_secret(db, settings, SPORTMONKS)
        except MissingCredentialError as error:
            print(error, file=sys.stderr)
            return 1

    status, body = get(token, "/leagues?per_page=50")
    if status != 200:
        print(f"Falha ao listar ligas: HTTP {status}", file=sys.stderr)
        return 1
    print("Ligas no plano:", ", ".join(sorted(str(lg.get("name")) for lg in data_of(body) or [])))

    chosen = pick_fixture(token)
    if chosen is None:
        print("Nenhum jogo ao vivo nem encerrado nos últimos 10 dias nas ligas do plano.")
        return 0
    fixture_id, label = chosen
    print(f"\nJogo analisado: {label} (id {fixture_id})")

    status, body = get(token, f"/fixtures/{fixture_id}?include={BASE_INCLUDES}")
    fixture = data_of(body) if status == 200 else None
    if not isinstance(fixture, dict):
        print(f"Falha ao ler o jogo: HTTP {status}")
        return 1
    stats = fixture.get("statistics") or []
    print(f"\nEstatísticas por time ({len({type_name(s) for s in stats})} tipos):")
    print("  " + ", ".join(sorted({type_name(s) for s in stats})))
    has = {type_name(s).lower() for s in stats}
    print(f"  Ataques perigosos: {'sim' if any('dangerous' in n for n in has) else 'não'}")
    events = fixture.get("events") or []
    print(f"\nEventos: {len(events)} ({dict(Counter(type_name(e) for e in events))})")
    lineups = fixture.get("lineups") or []
    details = [d for p in lineups for d in (p.get("details") or [])]
    print(f"\nEscalação: {len(lineups)} jogadores; {len({type_name(d) for d in details})} tipos de dado por jogador")
    if details:
        print("  " + ", ".join(sorted({type_name(d) for d in details})[:40]))

    for label_extra, include in EXTRA_INCLUDES.items():
        status, body = get(token, f"/fixtures/{fixture_id}?include={include}")
        if status != 200:
            print(f"\n{label_extra}: sem acesso (HTTP {status})")
            continue
        key = include.split(".")[0]
        rows = (data_of(body) or {}).get(key) or []
        minutes = sorted({r.get("minute") for r in rows if isinstance(r, dict) and r.get("minute") is not None})
        span = f", minutos {minutes[0]} a {minutes[-1]}" if minutes else ""
        print(f"\n{label_extra}: {len(rows)} registros{span}")
        if rows and key == "trends":
            print("  tipos: " + ", ".join(sorted({type_name(r) for r in rows})))

    rate = body.get("rate_limit") if isinstance(body, dict) else None
    if isinstance(rate, dict):
        print(f"\nRequisições restantes nesta hora (fixtures): {rate.get('remaining')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
