"""Refaz a liquidação de jogos encerrados cuja última foto do ao vivo não é a final (12/12/2026).

Até 12/12, a liquidação aceitava uma foto parada no meio do jogo (coletor travado em 29/11, acompanhamento encerrado
antes do apito, status "PST"). A correção do código faz a contagem sair só de fonte final (foto FT, AET ou PEN, ou o
CSV do football-data). Este script recalcula, com a contagem nova, o que já tinha sido liquidado nesses jogos:

- múltiplas (pernas e lucro);
- diário pré-live (sistema e método do usuário);
- previsões da calibração;
- estudos lacrados ainda abertos (valor das linhas, casa lenta): a entrada é corrigida sem mostrar o resultado; o
  script só diz quantas mudaram e anota o desvio no registro do estudo. Estudos já encerrados (CLV 24–48 h) não são
  alterados: só se conta quantas entradas caem nesses jogos.

Sem fonte final, o registro volta a "pendente" e espera o CSV (ou é anulado depois de 7 dias pela liquidação normal).

Uso (autorizado pelo usuário em 12/12/2026):
    docker compose exec api-dev python scripts/resettle_stalled_snapshots.py           # só mostra
    docker compose exec api-dev python scripts/resettle_stalled_snapshots.py --apply   # grava
"""

import argparse
import math
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select

from intellisports.api.deps import _session_factory
from intellisports.config import get_settings
from intellisports.models import (
    LiveSnapshot,
    Match,
    MultipleEntry,
    PredictionLog,
    PreliveJournalEntry,
    ProtocolRegistration,
)
from intellisports.services import calibration, prelive_journal
from intellisports.services import line_value_protocol as lvp

OPEN_STUDIES = ("line_value_cards_v1", "line_value_shots_on_v1", "line_value_team_corners_v1", "slow_book_pinnacle_v1")
CLOSED_STUDIES = ("clv_early_pinnacle_v1",)
NOTE = (
    "Correção de liquidação autorizada pelo usuário (12/12/2026): entradas de jogos cuja última foto do ao vivo "
    "não era a final (coletor travado em 29/11, acompanhamento encerrado antes do apito) foram recontadas só com "
    "fonte final (foto FT ou CSV). {n} entrada(s) mudaram; sem fonte final, voltam a pendentes. Critério e tamanho "
    "não mudam."
)


def stalled_matches(db: Any) -> list[Match]:
    last = (
        select(LiveSnapshot.match_id, func.max(LiveSnapshot.captured_at).label("at"))
        .where(LiveSnapshot.source == "api_football")
        .group_by(LiveSnapshot.match_id)
        .subquery()
    )
    snaps = db.execute(
        select(LiveSnapshot)
        .join(last, (LiveSnapshot.match_id == last.c.match_id) & (LiveSnapshot.captured_at == last.c.at))
        .where(LiveSnapshot.source == "api_football")  # a foto da Sportmonks pode ter o mesmo horário
    ).scalars()
    out = []
    for snap in snaps:
        if snap.status in lvp.FINAL_STATUSES:
            continue
        match = db.get(Match, snap.match_id)
        if match is not None and match.status == "finished":
            out.append(match)
    return out


def _leg(db: Any, leg: dict[str, Any]) -> str | None:
    match = db.get(Match, leg["match_id"])
    profit = calibration.profit(db, match, leg["market"], float(leg["line"] or 0.0), leg["side"], leg["odd"])
    if profit is None:
        return None
    return "won" if profit > 0 else "lost"


def multiples(db: Any, ids: set[int]) -> list[str]:
    out = []
    for row in db.scalars(select(MultipleEntry).where(MultipleEntry.settled_at.is_not(None))):
        if not any(leg["match_id"] in ids for leg in row.legs):
            continue
        legs = [dict(leg) for leg in row.legs]
        for leg in legs:
            if leg["match_id"] in ids and leg.get("result") in ("won", "lost"):
                if leg.get("result") == "won" and leg["side"] == "over":
                    continue  # "mais" que já passou da linha ao vivo: contagens só sobem, segue ganha
                leg["result"] = _leg(db, leg)
        results = [leg.get("result") for leg in legs]
        if "lost" in results:
            profit: float | None = -1.0
        elif all(r in ("won", "void") for r in results):
            won = [leg for leg in legs if leg.get("result") == "won"]
            profit = round(math.prod(leg["odd"] for leg in won) - 1, 4) if won else None
        else:
            profit = None  # perna sem fonte final: volta a pendente
        if profit != row.profit or legs != row.legs:
            out.append(f"múltipla #{row.id} ({row.family}, odd {row.odd}): {row.profit} → {profit}")
            row.legs = legs
            row.profit = profit
            if profit is None:
                row.settled_at = None
    return out


def journal(db: Any, ids: set[int]) -> list[str]:
    out = []
    rows = db.scalars(
        select(PreliveJournalEntry).where(
            PreliveJournalEntry.match_id.in_(ids),
            PreliveJournalEntry.settled_at.is_not(None),
            PreliveJournalEntry.void.is_(None),
        )
    ).all()
    for e in rows:
        match = db.get(Match, e.match_id)
        found = prelive_journal._counts(db, match, e.market)
        if found is None:
            out.append(f"diário #{e.id} ({e.method}, {e.selection_label}): {e.profit} → pendente (sem fonte final)")
            e.profit, e.settled_at, e.home_n, e.away_n = None, None, None, None
            continue
        profit = round(prelive_journal._profit(e, *found), 4)
        if (e.home_n, e.away_n) != found or profit != e.profit:
            out.append(
                f"diário #{e.id} ({e.method}, {e.selection_label}): contagem {e.home_n}×{e.away_n} → "
                f"{found[0]}×{found[1]}, lucro {e.profit} → {profit}"
            )
            e.home_n, e.away_n = found
            e.profit = profit
    return out


def predictions(db: Any, ids: set[int]) -> int:
    changed = 0
    rows = db.scalars(
        select(PredictionLog).where(
            PredictionLog.match_id.in_(ids), PredictionLog.settled_at.is_not(None), PredictionLog.void.is_(None)
        )
    ).all()
    for r in rows:
        match = db.get(Match, r.match_id)
        found = calibration.won_lost(db, match, r.market, r.line, r.side)
        if found is None:
            r.won, r.lost, r.settled_at = None, None, None
            changed += 1
        elif (round(r.won or 0, 6), round(r.lost or 0, 6)) != (round(found[0], 6), round(found[1], 6)):
            r.won, r.lost = found
            changed += 1
    return changed


def _study_profit(db: Any, key: str, entry: dict[str, Any]) -> tuple[float | None, int | None]:
    match = db.get(Match, entry["match_id"])
    line = float(entry["line"]) if entry.get("line") is not None else 0.0
    if key.startswith("line_value_"):
        from intellisports.evaluation import settlement

        total = lvp._total(db, match, entry["market"])
        if total is None:
            return None, None
        return round(settlement.profit("ou", line, entry["side"], entry["odd"], total, 0), 4), total
    profit = calibration.profit(db, match, entry["market"], line, entry["side"], entry["odd"])
    return (round(profit, 4) if profit is not None else None), None


def studies(db: Any, ids: set[int], now: datetime) -> list[str]:
    """Sem mostrar resultado: só quantas entradas caem nos jogos e quantas mudaram."""
    out = []
    for reg in db.scalars(select(ProtocolRegistration).where(ProtocolRegistration.key.in_(OPEN_STUDIES))):
        state = dict(reg.result or {})
        entries = [dict(e) for e in state.get("entries") or []]
        hit = changed = 0
        for entry in entries:
            if entry.get("match_id") not in ids or "profit" not in entry or entry.get("void"):
                continue
            hit += 1
            profit, total = _study_profit(db, reg.key, entry)
            if profit is None:
                for k in ("profit", "total", "closing_odd", "closing_prob", "clv", "clv_raw"):
                    entry.pop(k, None)
                changed += 1
            elif profit != entry["profit"] or (total is not None and total != entry.get("total")):
                entry["profit"] = profit
                if total is not None:
                    entry["total"] = total
                changed += 1
        if changed:
            deviations = list(state.get("deviations") or [])
            deviations.append({"at": now.isoformat(), "text": NOTE.format(n=changed)})
            reg.result = {**state, "entries": entries, "deviations": deviations}
        out.append(f"estudo {reg.key}: {hit} entrada(s) nesses jogos, {changed} corrigida(s)")
    for reg in db.scalars(select(ProtocolRegistration).where(ProtocolRegistration.key.in_(CLOSED_STUDIES))):
        hit = sum(1 for e in (reg.result or {}).get("entries") or [] if e.get("match_id") in ids)
        out.append(f"estudo encerrado {reg.key}: {hit} entrada(s) nesses jogos (não alterado)")
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="grava as correções")
    args = parser.parse_args()
    url = get_settings().database_url
    db = _session_factory(url.get_secret_value() if hasattr(url, "get_secret_value") else url)()
    now = datetime.now(UTC)
    games = stalled_matches(db)
    ids = {m.id for m in games}
    print(f"{len(ids)} jogos encerrados com a última foto não final: {sorted(ids)}")
    for line in multiples(db, ids) + journal(db, ids):
        print(" ", line)
    print(f"  calibração: {predictions(db, ids)} previsões recontadas")
    for line in studies(db, ids, now):
        print(" ", line)
    if args.apply:
        db.commit()
        print("gravado")
    else:
        db.rollback()
        print("simulação: nada gravado (use --apply)")


if __name__ == "__main__":
    main()
