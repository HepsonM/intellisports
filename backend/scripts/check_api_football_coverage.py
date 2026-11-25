"""Cobertura oficial da API-Football para as 5 ligas na temporada atual (para decidir a assinatura do Pro).

Uso (dentro do container da API, com a chave cadastrada em Conexões):
    docker compose exec api-dev python scripts/check_api_football_coverage.py

Gasta 1 requisição por liga (5 de 100 no plano grátis). Mostra, para cada liga, se o plano atual aceita a temporada
atual e o que a fonte declara cobrir: eventos, escalações, estatísticas por jogo, lesões, odds e previsões.
"""

import sys
import time
import urllib.parse

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from intellisports.config import get_settings
from intellisports.models import User
from intellisports.services.connections import API_FOOTBALL
from intellisports.services.credentials import MissingCredentialError, load_secret
from intellisports.services.http import get_json

BASE_URL = "https://v3.football.api-sports.io"
# Ids das ligas na API-Football e a temporada atual de cada uma (2026 = 2026/27 na Europa).
LEAGUES = {"EPL": 39, "SERIE_A": 135, "LA_LIGA": 140, "BUNDESLIGA": 78, "BRASILEIRAO": 71}
SEASON = 2026


def main() -> int:
    settings = get_settings()
    engine = create_engine(settings.database_url.get_secret_value())
    with Session(engine) as db:
        user = db.scalars(select(User)).first()
        try:
            key = load_secret(db, settings, API_FOOTBALL, user.id if user else None)
        except MissingCredentialError:
            print("Cadastre a chave da API-Football em Conexões.", file=sys.stderr)
            return 1
    headers = {"x-apisports-key": key}
    for league, league_id in LEAGUES.items():
        query = urllib.parse.urlencode({"id": league_id, "season": SEASON})
        response = get_json(f"{BASE_URL}/leagues?{query}", headers=headers)
        body = response.body if isinstance(response.body, dict) else {}
        if body.get("errors"):
            print(f"{league}: recusado pela fonte -> {body['errors']}")
        else:
            for item in body.get("response") or []:
                name = item.get("league", {}).get("name")
                for season in item.get("seasons") or []:
                    cov = season.get("coverage") or {}
                    fx = cov.get("fixtures") or {}
                    print(
                        f"{league} ({name}, {season.get('year')}, {season.get('start')} a {season.get('end')}): "
                        f"eventos={fx.get('events')} escalações={fx.get('lineups')} "
                        f"estatísticas_jogo={fx.get('statistics_fixtures')} jogadores={fx.get('statistics_players')} "
                        f"lesões={cov.get('injuries')} odds={cov.get('odds')} previsões={cov.get('predictions')}"
                    )
        print(f"   requisições restantes hoje: {response.headers.get('x-ratelimit-requests-remaining', '?')}")
        time.sleep(7)  # plano grátis: 10 requisições por minuto
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
