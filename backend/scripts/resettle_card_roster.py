"""Refaz a liquidação dos cartões nos jogos em que o filtro de técnico/banco tirava cartão de jogador (27/12/2026).

O filtro só aceitava o cartão de quem aparecia no elenco gravado na foto. Nas ligas menores a fonte manda o elenco
incompleto (Plymouth × Mansfield, 19/12: 31 nomes, sem os três jogadores que levaram amarelo), e esses cartões sumiam
da contagem. A auditoria de 27/12 (519 jogos desde 27/11) achou 42 jogos assim; em 32 dos 34 com CSV, o CSV contava
como a estatística do time. A correção (`alerts.restore_by_team_stats`) devolve os cartões até completar a estatística
do time na foto final; o cartão de técnico segue fora (a estatística também não conta).

Este script acha os jogos em que a contagem muda e recalcula, com a contagem nova, o que já tinha sido liquidado:
múltiplas, diário pré-live (sistema e método do usuário), previsões da calibração e estudos lacrados abertos (a entrada
é corrigida sem mostrar o resultado; o script só diz quantas mudaram e anota o desvio no registro). O estudo do Diário
de cartões (`journal_cards_v1`) lê o próprio diário: recebe só a anotação do desvio. Resultados já congelados (método
do usuário v1 e v2, CLV 24–48 h) não mudam. As regras ao vivo liquidam na hora da leitura e já saem com a conta nova.

Uso (autorização do usuário antes do --apply):
    docker compose exec api-dev python scripts/resettle_card_roster.py           # só mostra
    docker compose exec api-dev python scripts/resettle_card_roster.py --apply   # grava
"""

import argparse
import re
from datetime import UTC, datetime
from typing import Any

from resettle_stalled_snapshots import journal, multiples, predictions
from sqlalchemy import select

from intellisports.api.deps import _session_factory
from intellisports.config import get_settings
from intellisports.models import AlertEvent, LiveEvent, Match, PreliveJournalEntry, ProtocolRegistration
from intellisports.services import alerts
from intellisports.services import line_value_protocol as lvp

OPEN_STUDIES = ("line_value_cards_v1", "slow_book_pinnacle_v1")
NOTE_ONLY = ("journal_cards_v1", "multiple_value_v1")
NOTE = (
    "Correção de liquidação dos cartões (27/12/2026): o filtro de técnico/banco tirava cartões de jogadores quando a "
    "fonte mandava o elenco incompleto; agora os cartões voltam até completar a estatística do time na foto final. "
    "{what} Critério e tamanho não mudam."
)


def _side(events: list[LiveEvent], side: str) -> int:
    return alerts.card_points([e for e in events if e.side == side])


def changed_matches(db: Any) -> dict[int, tuple[tuple[int, int], tuple[int, int]]]:
    """Jogos em que a contagem dos cartões muda: {id: (antes, depois)}."""
    ids = db.scalars(
        select(LiveEvent.match_id).where(LiveEvent.source == "api_football", LiveEvent.type == "Card").distinct()
    ).all()
    restore = alerts.restore_by_team_stats
    out = {}
    for mid in ids:
        alerts.restore_by_team_stats = lambda events, kept, stats: kept
        before = alerts._card_events(db, mid)
        alerts.restore_by_team_stats = restore
        after = alerts._card_events(db, mid)
        if len(before) == len(after):
            continue
        pts = [(_side(evs, "home"), _side(evs, "away")) for evs in (before, after)]
        out[mid] = (pts[0], pts[1])
    return out


def studies(db: Any, ids: set[int], now: datetime) -> list[str]:
    """Sem mostrar resultado: só quantas entradas caem nos jogos e quantas mudaram."""
    out = []
    for reg in db.scalars(select(ProtocolRegistration).where(ProtocolRegistration.key.in_(OPEN_STUDIES))):
        if reg.finished_at is not None:
            continue
        state = dict(reg.result or {})
        entries = [dict(e) for e in state.get("entries") or []]
        hit = changed = 0
        for entry in entries:
            if entry.get("match_id") not in ids or "profit" not in entry or entry.get("void"):
                continue
            if "cards" not in str(entry.get("market") or ""):
                continue
            hit += 1
            match = db.get(Match, entry["match_id"])
            if reg.key.startswith("line_value_"):
                from intellisports.evaluation import settlement

                total = lvp._total(db, match, entry["market"])
                if total is None:
                    continue
                line = float(entry["line"]) if entry.get("line") is not None else 0.0
                profit = round(settlement.profit("ou", line, entry["side"], entry["odd"], total, 0), 4)
                if profit != entry["profit"] or total != entry.get("total"):
                    entry["profit"], entry["total"] = profit, total
                    changed += 1
            else:
                from intellisports.services import calibration

                line = float(entry["line"]) if entry.get("line") is not None else 0.0
                p = calibration.profit(db, match, entry["market"], line, entry["side"], entry["odd"])
                if p is not None and round(p, 4) != entry["profit"]:
                    entry["profit"] = round(p, 4)
                    changed += 1
        if changed:
            deviations = list(state.get("deviations") or [])
            what = f"{changed} entrada(s) recontada(s), sem ver resultado."
            deviations.append({"at": now.isoformat(), "text": NOTE.format(what=what)})
            reg.result = {**state, "entries": entries, "deviations": deviations}
        out.append(f"estudo {reg.key}: {hit} entrada(s) de cartões nesses jogos, {changed} corrigida(s)")
    return out


def note_only(db: Any, journal_ids: list[int], n_multiples: int, now: datetime) -> list[str]:
    out = []
    for reg in db.scalars(select(ProtocolRegistration).where(ProtocolRegistration.key.in_(NOTE_ONLY))):
        if reg.finished_at is not None:
            continue
        if reg.key == "journal_cards_v1":  # só as entradas do sistema decididas depois do registro
            n = len(
                db.scalars(
                    select(PreliveJournalEntry.id).where(
                        PreliveJournalEntry.id.in_(journal_ids),
                        PreliveJournalEntry.method == "system",
                        PreliveJournalEntry.decided_at >= reg.registered_at,
                    )
                ).all()
            )
        else:
            n = n_multiples
        if not n:
            continue
        state = dict(reg.result or {})
        deviations = list(state.get("deviations") or [])
        what = f"{n} registro(s) de origem (diário ou múltiplas) recontado(s)."
        deviations.append({"at": now.isoformat(), "text": NOTE.format(what=what)})
        reg.result = {**state, "deviations": deviations}
        out.append(f"estudo {reg.key}: desvio anotado ({n} registro(s) de origem)")
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="grava as correções")
    args = parser.parse_args()
    url = get_settings().database_url
    db = _session_factory(url.get_secret_value() if hasattr(url, "get_secret_value") else url)()
    now = datetime.now(UTC)
    games = changed_matches(db)
    ids = set(games)
    print(f"{len(ids)} jogos com a contagem de cartões alterada")
    for mid, (before, after) in sorted(games.items()):
        print(f"  jogo {mid}: {before[0]}×{before[1]} → {after[0]}×{after[1]}")
    mult = multiples(db, ids)
    jour = journal(db, ids)
    for line in mult + jour:
        print(" ", line)
    print(f"  calibração: {predictions(db, ids)} previsões recontadas")
    journal_ids = [int(m.group(1)) for line in jour if (m := re.match(r"diário #(\d+)", line))]
    live = db.scalars(
        select(AlertEvent.id).where(AlertEvent.match_id.in_(ids), AlertEvent.market.like("%cards%"))
    ).all()
    print(f"  regras ao vivo de cartões nesses jogos: {len(live)} entrada(s) (liquidam na leitura, com a conta nova)")
    for line in studies(db, ids, now) + note_only(db, journal_ids, len(mult), now):
        print(" ", line)
    if args.apply:
        db.commit()
        print("gravado")
    else:
        db.rollback()
        print("simulação: nada gravado (use --apply)")


if __name__ == "__main__":
    main()
