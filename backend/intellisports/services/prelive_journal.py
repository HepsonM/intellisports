"""Diário pré-live: o candidato de valor de cada mercado em cada jogo vira uma entrada simulada de 1 unidade.

Pedido do usuário em 28/11/2026: "se vale para o ao vivo, vale para o pré-live". Como o Diário das regras ao vivo,
cada candidato fica registrado com a decisão congelada e o resultado à mostra, para estudo e aprendizado:

- **Decisão:** até 70 min antes do apito, na foto de odds antecipada (a mesma regra dos estudos de valor das linhas):
  em cada mercado, o lado com valor (+5 pts sobre a casa sem margem, odd 1,40–5,00) de maior diferença, na casa de
  referência (Pinnacle primeiro). Um por família de mercado por jogo (antes de 30/11, um por mercado).
- **Liquidação:** 15 min depois da foto final do ao vivo (sem ela, 3 h depois do apito), como a casa liquida
  (90 minutos; jogo com prorrogação fica anulado, porque a contagem final inclui a prorrogação). CLV contra a foto
  de 1 h antes, na mesma casa e linha.
- **Fora da banca, do Agente de Risco e do N.** É a descrição do quadro de valor. Escolher depois só o mercado que
  deu certo é uma hipótese nova e exige pré-registro, com jogos novos.
- **Desde 30/11/2026** (análise das primeiras 127 entradas): chances com a calibração v2 (encolhidas na direção da
  casa), mercados de gols fora (modelo reprovado), uma entrada por família por jogo e resumo separado por referência
  (Pinnacle × casa comum). As entradas antigas ficam como foram decididas.
- **Mercados em estudo ficam de fora** (cartões e escanteios no total, chutes no gol, escanteios por time): mostrar
  aqui o resultado deles revelaria o placar guardado dos estudos.
"""

from datetime import datetime, timedelta
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.domain import markets
from intellisports.evaluation import settlement, stats
from intellisports.models import LineProjection, LiveSnapshot, Match, PreliveJournalEntry, PrematchOdds, as_utc
from intellisports.services import calibration, grid_lines, lines

FREEZE_BEFORE = timedelta(minutes=70)
SETTLE_AFTER = timedelta(hours=3)
SETTLE_AFTER_FINAL = timedelta(minutes=15)
GIVE_UP_AFTER = timedelta(days=7)
DECISION_SOURCE = "api_football_early"
CLOSING_SOURCE = "api_football"
CLOSE5_SOURCE = "api_football_close"  # live_feed.CLOSE_SOURCE: ~5 min antes do apito
LINE_MARKETS = ("home_cards", "away_cards", "home_goals", "away_goals")  # mais/menos de um time só
STUDY_MARKETS = ("cards", "corners", "shots_on", "home_corners", "away_corners")  # já em estudo (resultado guardado)
# Em calibração: o modelo não bate com o resultado real fora da amostra (não basta os candidatos caírem num lado só:
# a casa também pode puxar um lado). Fica visível nas telas, mas fora do diário. O monitor contínuo
# (`services/calibration.py`) põe e tira mercados daqui conforme o registro de previsões.
CALIBRATING = {
    "cards_ah": "P(mandante com mais cartões) superestimada em 1–3 pontos fora da amostra (2022–2026)",
}
# Modelo reprovado no histórico: fica nas telas e no registro de previsões (a calibração continua medindo), mas não
# entra no diário nem nas múltiplas até um modelo novo passar (decisão de 30/11/2026, depois de 127 entradas).
REJECTED_MODEL = "modelo de gols por time reprovado no histórico (Modelo 4, 28/11/2026): CLV −5,2%, banca quebrada"
REJECTED = {
    key: REJECTED_MODEL for key in ("goals_1x2", "goals_dc", "goals_ou", "goals_ah", "btts", "home_goals", "away_goals")
}
SHARP_BOOKS = ("pinnacle",)  # referência afiada: diferença contra ela pesa mais que contra uma casa comum
# Totais do jogo, só no método do usuário (o do sistema deixa de fora: em estudo ou modelo reprovado).
TOTAL_MARKETS = ("corners", "cards", "shots_on")
BOOK_KEYS = {
    "goals_ou": "goals_ou_books",
    "corners": "corners_books",
    "cards": "cards_lines",
    "shots_on": "shots_on_books",
}


def market_name(key: str) -> str:
    if key in grid_lines.GRID_MARKETS:
        return grid_lines.GRID_MARKETS[key].name
    market = lines.MARKETS.get(key)
    return market.name if market else key


def market_keys() -> list[str]:
    return [*LINE_MARKETS, *grid_lines.GRID_MARKETS]


def all_market_keys() -> list[str]:
    """Todos os mercados com previsão (os do diário, os em estudo e os em calibração): base da calibração."""
    return [*lines.MARKETS, *grid_lines.GRID_MARKETS]


def _line_picks(
    db: Session, match_id: int, key: str, row: PrematchOdds | None
) -> tuple[str | None, list[dict[str, Any]]]:
    market = lines.MARKETS[key]
    proj = db.get(LineProjection, (match_id, key))
    books = ((row.prices or {}).get(market.book_key) or {}) if row is not None else {}
    ref = lines._reference_book(books) if books else None
    if proj is None or ref is None:
        return None, []
    out = []
    for p in lines.picks(lines.ladder(proj.lam, proj.alpha, books[ref], market.lines)):
        side = "Mais" if p["side"] == "over" else "Menos"
        out.append({**p, "selection_label": f"{side} de {f'{p["line"]:g}'.replace('.', ',')}"})
    return ref, out


def candidates(
    db: Session, match_id: int, source: str, keys: tuple[str, ...] = LINE_MARKETS
) -> dict[str, tuple[str, list[dict[str, Any]]]]:
    """mercado → (casa, escolhas) com o preço de uma foto (`source`), sem a correção de calibração."""
    row = db.get(PrematchOdds, (match_id, source))
    out: dict[str, tuple[str, list[dict[str, Any]]]] = {}
    for key in keys:
        ref, found = _line_picks(db, match_id, key, row)
        if ref and found:
            out[key] = (ref, found)
    grids: dict[str, Any] = {}
    for market in grid_lines.GRID_MARKETS.values():
        ref, quotes = grid_lines.book_quotes(row, market)
        if not quotes:
            continue
        if market.base not in grids:
            grids[market.base] = grid_lines.grid_for(db, match_id, market.base)
        grid = grids[market.base]
        if grid is None:
            continue
        found = grid_lines.picks(market, grid, quotes)
        if ref and found:
            out[market.key] = (ref, found)
    return out


def freeze(db: Session, now: datetime) -> int:
    """Congela a decisão dos jogos que começam em até 70 minutos (cada mercado de cada jogo uma vez)."""
    soon = db.scalars(
        select(Match).where(
            Match.status == "scheduled", Match.kickoff_utc > now, Match.kickoff_utc <= now + FREEZE_BEFORE
        )
    ).all()
    from intellisports.services import cards_journal_protocol as cards_study
    from intellisports.services import strategy_review  # tardia: a revisão lê o diário

    added = logged = 0
    table = calibration.corrections(db)
    # Estudo do Diário de cartões aberto (pré-registro): calibração dos cartões congelada no registro, e a revisão
    # semanal não corta nem ajusta a família enquanto ele corre.
    frozen = cards_study.frozen_table(db)
    if frozen is not None:
        table = {**table, **frozen}
    families = {f: (strategy_review.is_cut(db, f"journal:{f}"), strategy_review.adjustments(db, f"journal:{f}"))
                for f in markets.FAMILIES}  # fmt: skip
    for match in soon:
        done = set(
            db.scalars(
                select(PreliveJournalEntry.market).where(
                    PreliveJournalEntry.match_id == match.id, PreliveJournalEntry.method == "system"
                )
            )
        )
        done_families = {markets.family_of(k) for k in done}
        row = db.get(PrematchOdds, (match.id, DECISION_SOURCE))
        if row is None:
            continue
        logged += calibration.log_match(db, match, DECISION_SOURCE, now)
        best_by_family: dict[str | None, tuple[str, str, dict[str, Any]]] = {}
        for key, (book, raw) in candidates(db, match.id, DECISION_SOURCE).items():
            # Em calibração sem correção própria ajustada, ou com modelo reprovado: fora. Com a correção v2 em vigor,
            # as chances já vêm encolhidas na direção da casa.
            if key in done or key in REJECTED or (key in CALIBRATING and key not in table):
                continue
            found = calibration.correct(key, raw, table)
            best = [p for p in found if p["value"]]
            if not best:
                continue
            # Família cortada pela revisão (acerto abaixo da casa com 100+ entradas) ou ajustes aprovados pelo usuário.
            cut, adj = families.get(markets.family_of(key) or "", (False, {}))
            if frozen is not None and cards_study.is_card_market(key):
                cut, adj = False, {}
            best = [
                p
                for p in best
                if not cut
                and strategy_review.allows(adj, odd=float(p["odd"]), market=key, book=book, edge=float(p["edge"]))
            ]
            if not best:
                continue
            p = max(best, key=lambda p: p["edge"])
            # Uma entrada por família por jogo (cartões do mandante, do visitante e handicap de cartões andam juntos:
            # o mesmo árbitro decide as três): fica a de maior diferença.
            family = markets.family_of(key)
            if family in done_families:
                continue
            if family not in best_by_family or p["edge"] > best_by_family[family][2]["edge"]:
                best_by_family[family] = (key, book, p)
        for key, book, p in best_by_family.values():
            db.add(
                PreliveJournalEntry(
                    match_id=match.id,
                    market=key,
                    line=p["line"],
                    side=p["side"],
                    selection_label=p["selection_label"],
                    odd=float(p["odd"]),
                    book=book,
                    model=float(p["model"]),
                    market_prob=float(p["market_prob"]),
                    edge=float(p["edge"]),
                    kickoff=as_utc(match.kickoff_utc),
                    decided_at=now,
                    price_at=as_utc(row.captured_at),
                )
            )
            added += 1
    if added or logged:
        db.commit()
    return added


def _last_snapshot(db: Session, match_id: int) -> LiveSnapshot | None:
    return db.scalars(
        select(LiveSnapshot)
        .where(LiveSnapshot.match_id == match_id, LiveSnapshot.source == "api_football")
        .order_by(LiveSnapshot.captured_at.desc())
        .limit(1)
    ).first()


def _base(key: str) -> str:
    """O que se conta no mercado: gols, escanteios, cartões ou chutes no gol."""
    if key in grid_lines.GRID_MARKETS:
        return grid_lines.GRID_MARKETS[key].base
    return key if key in TOTAL_MARKETS else key.split("_", 1)[1]


def _counts(db: Session, match: Match, key: str) -> tuple[int, int] | None:
    return grid_lines.actual_counts(db, match, _base(key))


def _profit(entry: PreliveJournalEntry, home: int, away: int) -> float:
    if entry.market in TOTAL_MARKETS:  # total do jogo (método do usuário)
        return settlement.profit("ou", float(entry.line or 0.0), entry.side, entry.odd, home + away, 0)
    if entry.market in grid_lines.GRID_MARKETS:
        return grid_lines.profit(grid_lines.GRID_MARKETS[entry.market], entry.line, entry.side, entry.odd, home, away)
    total = home if entry.market.startswith("home_") else away  # mais/menos de um time só
    return settlement.profit("ou", float(entry.line or 0.0), entry.side, entry.odd, total, 0)


def _closing(db: Session, entry: PreliveJournalEntry, source: str = CLOSING_SOURCE) -> float | None:
    """A odd da mesma casa, linha e lado na foto de fechamento (1 h antes; ou ~5 min antes, `CLOSE5_SOURCE`)."""
    if entry.method != "system":
        row = db.get(PrematchOdds, (entry.match_id, source))
        books = ((row.prices or {}).get(BOOK_KEYS.get(entry.market, "")) or {}) if row is not None else {}
        quote = (books.get(entry.book) or {}).get(f"{float(entry.line or 0.0):g}") or {}
        odd = quote.get(entry.side)
        return float(odd) if odd else None
    for key, (book, found) in candidates(db, entry.match_id, source).items():
        if key != entry.market or book != entry.book:
            continue
        for p in found:
            if p["side"] == entry.side and p["line"] == entry.line:
                return float(p["odd"])
    return None


def decided_early(entry: PreliveJournalEntry, home: int, away: int) -> float | None:
    """Lucro já garantido com a contagem de agora, ou None. Contagens só sobem: no "mais" o ganho máximo, no "menos"
    a perda e, em ambos marcam, os dois times já marcaram. Resultado, handicap e dupla chance podem virar."""
    if entry.market == "btts":
        if home > 0 and away > 0:
            return entry.odd - 1.0 if entry.side == "yes" else -1.0
        return None
    if entry.market in LINE_MARKETS:
        total = home if entry.market.startswith("home_") else away
    elif entry.market == "goals_ou" or entry.market in TOTAL_MARKETS:
        total = home + away
    else:
        return None
    now = settlement.profit("ou", float(entry.line or 0.0), entry.side, entry.odd, total, 0)
    if entry.side == "over" and now == entry.odd - 1.0:
        return now
    if entry.side == "under" and now == -1.0:
        return now
    return None


def settle(db: Session, now: datetime) -> int:
    pending = db.scalars(
        select(PreliveJournalEntry).where(PreliveJournalEntry.settled_at.is_(None), PreliveJournalEntry.void.is_(None))
    ).all()
    changed = 0
    for entry in pending:
        match = db.get(Match, entry.match_id)
        kickoff = as_utc(entry.kickoff)
        if match is None or match.status in ("cancelled", "postponed"):
            entry.void, entry.settled_at = "jogo cancelado ou adiado", now
            changed += 1
            continue
        snap = _last_snapshot(db, match.id)
        # Encerrado pelo calendário ou pela foto final do ao vivo (o calendário das ligas atualiza de hora em hora).
        if match.status != "finished" and not (snap is not None and snap.status in ("FT", "AET", "PEN")):
            if now > kickoff + GIVE_UP_AFTER:
                entry.void, entry.settled_at = "sem resultado em 7 dias", now
                changed += 1
            elif entry.profit is None and snap is not None:
                # Ao vivo: o que já está garantido aparece na hora ("decidida aos 67'"); no apito final, a liquidação
                # confere de novo com a contagem final (gol ou cartão retirado pelo VAR corrige o resultado).
                live = grid_lines.live_counts(db, match, _base(entry.market))
                early = decided_early(entry, live[0], live[1]) if live else None
                if live and early is not None:
                    entry.home_n, entry.away_n, entry.decided_minute = live
                    entry.profit = round(early, 4)
                    changed += 1
            continue
        if snap is not None and snap.status in ("AET", "PEN"):
            entry.void, entry.settled_at = "prorrogação: a casa liquida nos 90 minutos", now
            entry.profit = None  # o que tinha sido decidido ao vivo também é devolvido
            changed += 1
            continue
        ready = (
            now >= as_utc(snap.captured_at) + SETTLE_AFTER_FINAL
            if snap is not None and snap.status == "FT"
            else now >= kickoff + SETTLE_AFTER
        )
        if not ready:
            continue
        found = _counts(db, match, entry.market)
        if found is None:
            if now > kickoff + GIVE_UP_AFTER:
                entry.void, entry.settled_at = "sem resultado em 7 dias", now
                changed += 1
            continue
        entry.home_n, entry.away_n = found
        entry.profit = round(_profit(entry, *found), 4)
        entry.closing_odd = _closing(db, entry)
        entry.clv = round(entry.odd / entry.closing_odd - 1, 4) if entry.closing_odd else None
        entry.close5_odd = _closing(db, entry, CLOSE5_SOURCE)  # medição: a foto de 1 h quase nunca se mexe
        entry.clv5 = round(entry.odd / entry.close5_odd - 1, 4) if entry.close5_odd else None
        entry.settled_at = now
        changed += 1
    if changed:
        db.commit()
    return changed


def run(db: Session, now: datetime) -> str:
    from intellisports.services import user_method  # tardia: o método do usuário usa este módulo

    frozen = freeze(db, now)
    mine = user_method.freeze(db, now)
    settled = settle(db, now)
    predictions = calibration.settle(db, now)
    second = user_method.run_v2(db, now)
    from intellisports.services import cards_journal_protocol

    cards = cards_journal_protocol.run(db, now)
    return (
        f"{frozen} entradas decididas (+{mine} do método do usuário, {second}), {settled} liquidadas; "
        f"{predictions} previsões liquidadas (calibração); estudo dos cartões: {cards}"
    )


def _summary(rows: list[PreliveJournalEntry]) -> dict[str, Any]:
    done = [r for r in rows if r.profit is not None and not r.void]
    profits = np.array([r.profit for r in done], dtype=float)
    wins = sum(1 for r in done if (r.profit or 0) > 0)
    losses = sum(1 for r in done if (r.profit or 0) < 0)
    clvs = [r.clv for r in done if r.clv is not None]
    tested = stats.mean_test(profits) if len(done) >= 3 else None
    return {
        "entries": len(rows),
        "pending": sum(1 for r in rows if r.settled_at is None and r.profit is None and not r.void),
        "decided_live": sum(1 for r in rows if r.settled_at is None and r.profit is not None),
        "void": sum(1 for r in rows if r.void),
        "settled": len(done),
        "wins": wins,
        "losses": losses,
        "hit_rate": round(wins / (wins + losses), 3) if wins + losses else None,
        "model_prob": round(float(np.mean([r.model for r in done])), 3) if done else None,
        "market_prob": round(float(np.mean([r.market_prob for r in done])), 3) if done else None,
        "avg_odd": round(float(np.mean([r.odd for r in done])), 2) if done else None,
        "profit": round(float(profits.sum()), 2) if done else None,
        "roi": round(float(profits.mean()), 4) if done else None,
        "p_value": round(tested[1], 4) if tested else None,
        "clv": round(float(np.mean(clvs)), 4) if clvs else None,
        "clv_entries": len(clvs),
    }


def evaluation(db: Session) -> dict[str, Any]:
    """Avaliação contínua: por mercado e no total (acerto × chance prevista pelo modelo e pela casa, ROI, CLV)."""
    rows = list(db.scalars(select(PreliveJournalEntry).where(PreliveJournalEntry.method == "system")))
    by_market = []
    for key in market_keys():
        mine = [r for r in rows if r.market == key]
        if mine:
            by_market.append({"market": key, "market_name": market_name(key), **_summary(mine)})
    sharp = [r for r in rows if r.book in SHARP_BOOKS]
    soft = [r for r in rows if r.book not in SHARP_BOOKS]
    return {
        "total": _summary(rows),
        # Contra a Pinnacle (afiada) × contra uma casa comum: a diferença contra a casa comum pesa menos.
        "by_reference": [
            {"key": "sharp", "label": "Contra a Pinnacle (referência afiada)", **_summary(sharp)},
            {"key": "soft", "label": "Sem referência afiada (só outras casas)", **_summary(soft)},
        ],
        "rejected": [{"market": k, "market_name": market_name(k), "reason": v} for k, v in REJECTED.items()],
        "markets": by_market,
        "calibrating": [{"market": k, "market_name": market_name(k), "reason": v} for k, v in CALIBRATING.items()],
        "in_study": [{"market": k, "market_name": market_name(k)} for k in STUDY_MARKETS],
    }
