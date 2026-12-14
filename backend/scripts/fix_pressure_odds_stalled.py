"""Corrige 3 entradas do estudo lacrado "pressão contra a odd" (autorizado pelo usuário em 14/12/2026).

Nos jogos 20545, 20547 e 20826, de 29/11, o coletor travou antes do apito final, e a entrada foi registrada sem que o
fim do jogo fosse visto. O script grava a foto final da API-Football, recalcula o resultado dessas entradas com a regra
congelada e anota o desvio. Não mostra resultado nenhum: só quantas entradas mudaram.

    docker compose exec api-dev python scripts/fix_pressure_odds_stalled.py           # só mostra
    docker compose exec api-dev python scripts/fix_pressure_odds_stalled.py --apply   # grava
"""

import argparse
from datetime import UTC, datetime

from sqlalchemy import select

from intellisports.api.deps import _session_factory
from intellisports.config import get_settings
from intellisports.models import Match, ProtocolRegistration
from intellisports.services import alerts, api_football, live, live_feed, replay
from intellisports.services import goal_signal_protocol as goal_signal
from intellisports.services import pressure_odds_protocol as pressure_odds
from intellisports.services.credentials import load_secret

MATCH_IDS = (20545, 20547, 20826)
NOTE = (
    "Correção de liquidação autorizada pelo usuário (14/12/2026): nos jogos 20545, 20547 e 20826, de 29/11, o coletor "
    "travou antes do apito final. As entradas foram recalculadas com a foto final da API-Football; {n} mudaram. Regra, "
    "tamanho e critério não mudam."
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    apply = parser.parse_args().apply
    settings, now = get_settings(), datetime.now(UTC)
    with _session_factory(settings.database_url.get_secret_value())() as db:
        matches = {m.api_football_id: m for m in db.scalars(select(Match).where(Match.id.in_(MATCH_IDS)))}
        key = load_secret(db, settings, live_feed.API_FOOTBALL)
        ids = "-".join(str(i) for i in matches)
        for item in api_football.call(db, key, f"/fixtures?ids={ids}", now):
            state = api_football.parse_fixture(item)
            match = matches[state.fixture_id]
            same = (state.home_goals, state.away_goals) == (match.home_goals, match.away_goals)
            if state.status not in api_football.FINISHED or not same:
                raise SystemExit(f"jogo {match.id}: a fonte não confirma o placar final; nada gravado")
            live.store_state(db, match, state, now, live_feed.SOURCE)

        reg = db.scalars(
            select(ProtocolRegistration).where(ProtocolRegistration.key == pressure_odds.PROTOCOL_KEY)
        ).one()
        if reg.finished_at is not None:
            raise SystemExit("estudo já encerrado: nada gravado")
        config = alerts.RuleConfig.model_validate(reg.protocol["rule"])
        study = dict(reg.result or {})
        entries = [dict(e) for e in study["entries"]]
        seen = changed = 0
        for match in matches.values():
            result = replay.ReplayResult()
            replay.replay_steps(db, config, match, replay.load_steps(db, match), result)
            fresh = {e["minute"]: e for e in result.entries}
            for entry in entries:
                if entry["match_id"] != match.id:
                    continue
                seen += 1
                new = fresh.get(entry["minute"])
                if new is None or new["profit"] is None or new["odd"] != entry["odd"]:
                    raise SystemExit(f"jogo {match.id}: a entrada recalculada não é a mesma; nada gravado")
                if new["profit"] != entry["profit"]:
                    entry["profit"] = new["profit"]
                    changed += 1
        print(f"pressão contra a odd: {seen} entradas conferidas, {changed} mudaram")
        if not study.get("stalled_fix"):
            notes = [*(study.get("deviations") or []), {"at": now.isoformat(), "text": NOTE.format(n=changed)}]
            reg.result = {**study, "entries": entries, "deviations": notes, "stalled_fix": now.isoformat()}

        # Só confere (sem gravar): o outro estudo que processa cada jogo uma vez tem algum rótulo diferente?
        other = db.scalars(
            select(ProtocolRegistration).where(ProtocolRegistration.key == goal_signal.PROTOCOL_KEY)
        ).first()
        if other is not None:
            wrong = 0
            for game in (other.result or {}).get("games") or []:
                events = live.events_of(db, game["match_id"], live_feed.SOURCE)
                goals = [e for e in events if e.type == "Goal" and e.detail not in goal_signal.EXCLUDED_GOALS]
                for row in game["rows"] if game["match_id"] in MATCH_IDS else []:
                    minute = int(row["checkpoint"].split()[1])
                    scored = any(g.side == row["side"] and 0 < g.minute - minute <= goal_signal.WINDOW for g in goals)
                    wrong += int(scored) != row["scored"]
            print(f"quando o gol tende a sair: {wrong} rótulos diferentes nesses jogos (nada alterado)")
        if apply:
            db.commit()
            print("gravado")
        else:
            db.rollback()
            print("simulação: nada gravado")


if __name__ == "__main__":
    main()
