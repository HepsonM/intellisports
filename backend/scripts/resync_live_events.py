"""Ressincroniza os eventos dos jogos encerrados com a lista final da API-Football.

Até 26/11/2026 o coletor só acrescentava eventos: gol anulado ou substituição renumerada pela fonte ficavam no banco
(7 de 23 jogos com gols a mais que o placar). Este script pede a lista final (`/fixtures?ids=`, 20 jogos por
requisição) e deixa os eventos gravados iguais a ela. Não grava fotos novas.

Uso: `python scripts/resync_live_events.py` (só mostra) e `--apply` (grava).
"""

import argparse
import time
from datetime import UTC, datetime

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from intellisports.config import get_settings
from intellisports.models import LiveEvent, Match
from intellisports.services import api_football, live
from intellisports.services.connections import API_FOOTBALL
from intellisports.services.credentials import load_secret

BATCH = 20


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    settings = get_settings()
    factory = sessionmaker(create_engine(settings.database_url.get_secret_value()))
    with factory() as db:
        ids = set(db.scalars(select(LiveEvent.match_id).where(LiveEvent.source == live.API_FOOTBALL_SOURCE)))
        matches = [
            m
            for m in db.scalars(select(Match).where(Match.id.in_(ids), Match.status == "finished"))
            if m.api_football_id
        ]
        by_fixture = {m.api_football_id: m for m in matches}
        key = load_secret(db, settings, API_FOOTBALL)
        now = datetime.now(UTC)
        added = removed = 0
        fixtures = sorted(by_fixture)
        for start in range(0, len(fixtures), BATCH):
            if start:
                time.sleep(1.5)
            chunk = "-".join(str(f) for f in fixtures[start : start + BATCH])
            for item in api_football.call(db, key, f"/fixtures?ids={chunk}", now):
                state = api_football.parse_fixture(item)
                match = by_fixture.get(state.fixture_id)
                if match is None or state.status not in api_football.FINISHED:
                    continue
                a, r = live.sync_events(db, match.id, state.events, now, live.API_FOOTBALL_SOURCE)
                if a or r:
                    print(f"jogo {match.id}: {a} eventos novos, {r} retirados")
                added, removed = added + a, removed + r
        print(f"{len(matches)} jogos: {added} eventos novos, {removed} retirados")
        if args.apply:
            db.commit()
            print("gravado")
        else:
            db.rollback()


if __name__ == "__main__":
    main()
