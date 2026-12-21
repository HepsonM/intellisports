"""Entradas num formato único, venham de onde vierem: estudos (protocolos), apostas no papel, palpites e regras antigas.

Antes, cada origem tinha tela e formato próprios (Diário, Sinais e apostas, contadores da Observação). Aqui todas viram
a mesma ficha: jogo, mercado, linha e lado, quando foi decidida, odd e casa, chance do modelo × casa sem margem,
fechamento e CLV, situação e resultado.

Estudos: desde 28/11/2026, por decisão do usuário, cada entrada mostra o ganhou/perdeu assim que liquida, mas o
acumulado do estudo (lucro, acerto, p) segue guardado até a regra de parada; a mudança está anotada no registro de cada
estudo como desvio. O tamanho fixo (300) continua: ver entradas não muda quando o estudo termina.
"""

import uuid
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.domain.markets import FAMILIES, MOMENTS, MULTIPLE_FAMILY, family_of
from intellisports.models import Match, MultipleEntry, PaperBet, PreliveJournalEntry, ProtocolRegistration, Team, as_utc
from intellisports.services import alerts, journal, lines, paper_betting
from intellisports.services.leagues import ALL_LEAGUES, LIVE_ONLY_LEAGUES

BRASILIA = ZoneInfo("America/Sao_Paulo")
ORIGINS = {
    "study": "Estudos",
    "journal": "Diário",
    "multiple": "Múltiplas",
    "signal": "Apostas no papel",
    "manual": "Palpites",
    "rule": "Regras antigas",
}
STATUS = {"pending": "Aguardando o fim", "settled": "Liquidada", "void": "Anulada"}
PRESSURE_ODDS_KEY = "pressure_vs_live_odds_v1"
STUDY_SHORT = {
    "line_value_cards_v1": "Valor dos cartões",
    "line_value_shots_on_v1": "Valor dos chutes no gol",
    "line_value_team_corners_v1": "Valor dos escanteios por time",
    PRESSURE_ODDS_KEY: "Pressão × odd ao vivo",
    "clv_early_pinnacle_v1": "CLV 24–48 h (Pinnacle)",
    "slow_book_pinnacle_v1": "Casa lenta × Pinnacle",
    "player_shots_value_v1": "Chutes do jogador × Bet365",
}
BET_SELECTIONS = {"home": "Mandante", "draw": "Empate", "away": "Visitante", "over": "Mais", "under": "Menos"}
BET_MARKETS = {"1x2": "Resultado", "ou": "Gols", "ah": "Handicap asiático"}


def _br(x: float) -> str:
    return f"{x:g}".replace(".", ",")


def _match_info(db: Session, ids: set[int]) -> dict[int, dict[str, Any]]:
    out: dict[int, dict[str, Any]] = {}
    matches = list(db.scalars(select(Match).where(Match.id.in_(ids))))
    team_ids = {m.home_team_id for m in matches} | {m.away_team_id for m in matches}
    teams = {t.id: t for t in db.scalars(select(Team).where(Team.id.in_(team_ids)))}  # uma consulta só
    for m in matches:
        home, away = teams.get(m.home_team_id), teams.get(m.away_team_id)
        league = ALL_LEAGUES.get(m.league) or LIVE_ONLY_LEAGUES.get(m.league)
        out[m.id] = {
            "match_id": m.id,
            "home": home.name if home else "",
            "away": away.name if away else "",
            "home_api_id": home.api_football_id if home else None,
            "away_api_id": away.api_football_id if away else None,
            "league": m.league,
            "league_name": league.name if league else m.league,
            "kickoff": as_utc(m.kickoff_utc).isoformat(),
            "match_status": m.status,
            "score": f"{m.home_goals} × {m.away_goals}" if m.home_goals is not None else None,
        }
    return out


def _study_entries(db: Session, user_id: uuid.UUID) -> list[dict[str, Any]]:
    from intellisports.services import line_value_protocol as lvp  # tardia: o protocolo importa a observação

    out: list[dict[str, Any]] = []
    regs = db.scalars(select(ProtocolRegistration).where(ProtocolRegistration.user_id == user_id)).all()
    for reg in regs:
        # 30/11/2026 (opção A do usuário, redesenho de Estudos): o resultado de cada entrada também fica lacrado até a
        # regra de parada. Mostrar o ganhou/perdeu entrada por entrada (decisão de 28/11) deixava somar o total de
        # cabeça. A entrada continua visível (jogo, mercado, odd); o resultado abre com o estudo.
        aggregate_hidden = reg.finished_at is None
        hidden = aggregate_hidden
        name = STUDY_SHORT.get(reg.key, (reg.protocol or {}).get("name", reg.key))
        title = (reg.protocol or {}).get("name", name)
        state = reg.result or {}
        if reg.key in lvp.SPECS:
            spec = lvp.SPECS[reg.key]
            for e in state.get("entries") or []:
                market = lines.MARKETS.get(e["market"])
                settled = "profit" in e
                early = not settled and "early_profit" in e  # garantido ao vivo; o apito final confere de novo
                profit = e.get("profit") if settled else e.get("early_profit")
                text = _result_text(profit, e.get("total") if settled else e.get("live_total"))
                if early and text:
                    text += f" · decidida aos {e.get('decided_minute')}'"
                out.append(
                    {
                        "id": f"{reg.key}:{e['match_id']}:{e['market']}",
                        "origin": "study",
                        "study_key": reg.key,
                        "study_name": name,
                        "study_title": title,
                        "descriptive": not spec.counts(e["market"]),
                        "match_id": e["match_id"],
                        "market": e["market"],
                        "market_label": market.name if market else e["market"],
                        "selection_label": f"{'Mais' if e['side'] == 'over' else 'Menos'} de {_br(e['line'])}",
                        "odd": e["odd"],
                        "book": spec.book,
                        "decided_at": e.get("decided_at"),
                        "minute": None,
                        "model_prob": e.get("model"),
                        "market_prob": e.get("market_prob"),
                        "edge": e.get("edge"),
                        "closing_odd": e.get("closing_odd"),
                        "clv": e.get("clv"),
                        "status": "void" if e.get("void") else ("settled" if settled or early else "pending"),
                        "result_hidden": hidden,
                        "aggregate_hidden": aggregate_hidden,
                        "profit": None if hidden else profit,
                        "result_text": e.get("void") or (None if hidden else text),
                    }
                )
        elif reg.key in ("clv_early_pinnacle_v1", "slow_book_pinnacle_v1", "player_shots_value_v1"):
            from intellisports.services import prelive_journal  # tardia: o diário importa as linhas

            for e in state.get("entries") or []:
                settled = "profit" in e
                out.append(
                    {
                        "id": f"{reg.key}:{e['match_id']}:{e['market']}",
                        "origin": "study",
                        "study_key": reg.key,
                        "study_name": name,
                        "study_title": title,
                        "descriptive": False,
                        "match_id": e["match_id"],
                        "market": e["market"],
                        "market_label": "Chutes do jogador"
                        if e["market"] == "player_shots"
                        else prelive_journal.market_name(e["market"]),
                        "selection_label": e.get("selection_label") or e["side"],
                        "odd": e["odd"],
                        "book": e.get("book") or "pinnacle",
                        "decided_at": e.get("decided_at"),
                        "minute": None,
                        "model_prob": e.get("model"),
                        "market_prob": e.get("market_prob"),
                        "edge": e.get("edge"),
                        "closing_odd": e.get("closing_odd"),
                        "clv": e.get("clv"),
                        "status": "void" if e.get("void") else ("settled" if settled else "pending"),
                        "result_hidden": hidden,
                        "aggregate_hidden": aggregate_hidden,
                        "profit": None if hidden else e.get("profit"),
                        "result_text": e.get("void") or (None if hidden else _result_text(e.get("profit"), None)),
                    }
                )
        elif reg.key == PRESSURE_ODDS_KEY:
            for e in state.get("entries") or []:
                out.append(
                    {
                        "id": f"{reg.key}:{e['match_id']}",
                        "origin": "study",
                        "study_key": reg.key,
                        "study_name": name,
                        "study_title": title,
                        "descriptive": False,
                        "match_id": e["match_id"],
                        "market": "next_goal_side",
                        "market_label": "Próximo gol do time que pressiona",
                        "selection_label": f"Próximo gol: {'mandante' if e.get('side') == 'home' else 'visitante'}",
                        "odd": e.get("odd"),
                        "book": "ao vivo",
                        "decided_at": None,
                        "minute": e.get("minute"),
                        "model_prob": None,
                        "market_prob": e.get("fair"),
                        "edge": None,
                        "closing_odd": None,
                        "clv": None,
                        "status": "settled",
                        "result_hidden": hidden,
                        "aggregate_hidden": aggregate_hidden,
                        "profit": None if hidden else e.get("profit"),
                        "result_text": None if hidden else _result_text(e.get("profit"), None),
                    }
                )
    return out


def _result_text(profit: float | None, total: int | None) -> str | None:
    if profit is None:
        return None
    word = "ganhou" if profit > 0 else ("perdeu" if profit < 0 else "devolvida")
    return f"{word} ({profit:+.2f} u)" + (f" · total {total}" if total is not None else "")


def _rule_entries(db: Session, user_id: uuid.UUID) -> list[dict[str, Any]]:
    out = []
    for e in journal.entries(db, user_id, limit=2000):
        status = "pending" if e.status == "pendente" else ("void" if e.status == "sem odd" else "settled")
        side = {"home": e.home, "away": e.away}.get(e.side or "", "")
        label = alerts.TARGETS.get(e.market or "", e.market or "")
        out.append(
            {
                "id": f"rule:{e.id}",
                "origin": "rule",
                "rule_id": e.rule_id,
                "study_key": None,
                "study_name": e.rule,
                "descriptive": False,
                "match_id": e.match_id,
                "market": e.market,
                "market_label": label,
                "selection_label": f"{side} · linha {_br(e.line)}" if side and e.line is not None else (side or label),
                "odd": e.odd,
                "book": "ao vivo",
                "decided_at": e.at.isoformat(),
                "minute": e.minute,
                "model_prob": None,
                "market_prob": e.fair,
                "edge": None,
                "closing_odd": None,
                "clv": None,
                "status": status,
                "result_hidden": False,
                "profit": e.profit,
                "result_text": e.decided_text or e.status,
            }
        )
    return out


def _journal_entries(db: Session) -> list[dict[str, Any]]:
    """Diário pré-live: candidatos de valor congelados antes do apito (descritivo, resultado à mostra)."""
    from intellisports.services import prelive_journal  # tardia: o diário importa as linhas

    out = []
    for e in db.scalars(select(PreliveJournalEntry)):
        total = None if e.home_n is None else f"{e.home_n} × {e.away_n}"
        early = e.settled_at is None and e.profit is not None
        status = "void" if e.void else ("settled" if e.settled_at or early else "pending")
        result = _result_text(e.profit, None)
        if early and result:
            result += f" · decidida aos {e.decided_minute}'"
        text = e.void or (f"{result} · {total}" if result and total else result)
        out.append(
            {
                "id": f"journal:{e.id}",
                "origin": "journal",
                "study_key": None,
                "study_name": "Diário · Seu método (últimos 10 jogos)" if e.method == "user_l10" else "Diário pré-live",
                "method": e.method,
                "descriptive": True,
                "match_id": e.match_id,
                "market": e.market,
                "market_label": prelive_journal.market_name(e.market),
                "selection_label": e.selection_label,
                "odd": e.odd,
                "book": e.book,
                "decided_at": as_utc(e.decided_at).isoformat(),
                "minute": None,
                "model_prob": e.model,
                "market_prob": e.market_prob,
                "edge": e.edge,
                "closing_odd": e.closing_odd,
                "clv": e.clv,
                "clv5": e.clv5,
                "status": status,
                "result_hidden": False,
                "profit": None if e.void else e.profit,  # decidida ao vivo e depois devolvida (prorrogação)
                "result_text": text,
            }
        )
    return out


def _multiple_entries(db: Session) -> list[dict[str, Any]]:
    """Múltiplas registradas: uma entrada cada, presa ao jogo da primeira perna (o apito que a decide primeiro)."""
    from intellisports.services import multiples  # tardia: as múltiplas importam o diário

    out = []
    for row in db.scalars(select(MultipleEntry)):
        legs = row.legs or []
        if not legs:
            continue
        family = MULTIPLE_FAMILY.get(row.family, "gols")
        status = "void" if row.void else ("settled" if row.profit is not None else "pending")
        out.append(
            {
                "id": f"multiple:{row.id}",
                "origin": "multiple",
                "study_key": None,
                "study_name": multiples.FAMILIES.get(row.family, "Múltipla"),
                "descriptive": True,
                "match_id": legs[0]["match_id"],
                "market": f"multiple_{row.family}",
                "family": family,
                "market_label": multiples.FAMILIES.get(row.family, "Múltipla"),
                "selection_label": f"{len(legs)} jogos · " + " + ".join(leg["selection_label"] for leg in legs),
                "odd": row.odd,
                "book": legs[0].get("book"),
                "decided_at": as_utc(row.decided_at).isoformat(),
                "minute": None,
                "model_prob": row.model_prob,
                "market_prob": row.market_prob,
                "edge": round(row.model_prob * row.odd - 1, 4),
                "closing_odd": None,
                "clv": None,
                "status": status,
                "result_hidden": False,
                "profit": row.profit,
                "result_text": row.void or (_result_text(row.profit, None) if row.profit is not None else None),
                "legs": len(legs),
            }
        )
    return out


def _bet_entries(db: Session, user_id: uuid.UUID) -> list[dict[str, Any]]:
    out = []
    for bet in db.scalars(select(PaperBet).where(PaperBet.user_id == user_id)):
        match = db.get(Match, bet.match_id)
        clv_by_ref = paper_betting.closing_clv(db, bet, match) if match is not None else {}
        clv = clv_by_ref.get("pinnacle", next(iter(clv_by_ref.values()), None))
        line = f" {_br(bet.line)}" if bet.market in ("ou", "ah") else ""
        out.append(
            {
                "id": f"bet:{bet.id}",
                "origin": "signal" if bet.origin == "signal" else "manual",
                "study_key": None,
                "study_name": None,
                "descriptive": False,
                "match_id": bet.match_id,
                "market": bet.market,
                "market_label": BET_MARKETS.get(bet.market, bet.market),
                "selection_label": f"{BET_SELECTIONS.get(bet.selection, bet.selection)}{line}",
                "odd": bet.odd,
                "book": bet.price_source,
                "decided_at": as_utc(bet.created_at).isoformat(),
                "minute": None,
                "model_prob": None,
                "market_prob": None,
                "edge": None,
                "closing_odd": None,
                "clv": clv,
                "status": {"open": "pending", "settled": "settled", "void": "void"}.get(bet.status, bet.status),
                "result_hidden": False,
                "profit": bet.profit,
                "result_text": bet.outcome,
                "stake": bet.stake,
            }
        )
    return out


def _local_day(iso: str) -> date:
    return datetime.fromisoformat(iso).astimezone(BRASILIA).date()


def listing(
    db: Session,
    user_id: uuid.UUID,
    origin: str | None = None,
    status: str | None = None,
    market: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    match_id: int | None = None,
    study: str | None = None,
    moment: str | None = None,
    family: str | None = None,
    include_rules: bool = True,
) -> dict[str, Any]:
    """Todas as entradas no formato único, filtradas, da mais recente para a mais antiga, com o resumo."""
    rows = [
        *_study_entries(db, user_id),
        *_journal_entries(db),
        *_multiple_entries(db),
        *_bet_entries(db, user_id),
        *(_rule_entries(db, user_id) if include_rules else []),
    ]
    info = _match_info(db, {r["match_id"] for r in rows})
    out = []
    for r in rows:
        game = info.get(r["match_id"])
        if game is None:
            continue
        fam = r.get("family") or family_of(r["market"])
        when = "live" if r.get("minute") is not None else "pre"
        r = {
            **r,
            **game,
            "origin_label": ORIGINS[r["origin"]],
            "status_label": STATUS.get(r["status"], r["status"]),
            "kind": r["origin"],
            "moment": when,
            "moment_label": MOMENTS[when],
            "family": fam,
            "family_label": FAMILIES.get(fam or "", "Outros"),
        }
        day = _local_day(r["kickoff"])
        if origin and r["origin"] != origin:
            continue
        if status and r["status"] != status:
            continue
        if market and r["market"] != market:
            continue
        if match_id and r["match_id"] != match_id:
            continue
        if study and r.get("study_key") != study:
            continue
        if moment and r["moment"] != moment:
            continue
        if family and r["family"] != family:
            continue
        if (date_from and day < date_from) or (date_to and day > date_to):
            continue
        out.append(r)
    out.sort(key=lambda r: (r["decided_at"] or r["kickoff"], r["id"]), reverse=True)
    return {"summary": summary(out), "entries": out}


def summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Por origem: quantas entradas, liquidadas e, só onde o resultado pode ser visto, lucro e acerto."""
    out: dict[str, Any] = {}
    for key, label in ORIGINS.items():
        mine = [r for r in rows if r["origin"] == key]
        visible = [
            r
            for r in mine
            if not r["result_hidden"]
            and not r.get("aggregate_hidden")
            and r["status"] == "settled"
            and r["profit"] is not None
        ]
        clvs = [r["clv"] for r in mine if r["clv"] is not None]
        out[key] = {
            "label": label,
            "entries": len(mine),
            "settled": sum(1 for r in mine if r["status"] == "settled"),
            "hidden": sum(1 for r in mine if r["result_hidden"] or r.get("aggregate_hidden")),
            "profit": round(sum(r["profit"] for r in visible), 2) if visible else None,
            "hit_rate": round(sum(1 for r in visible if r["profit"] > 0) / len(visible), 3) if visible else None,
            "clv": round(sum(clvs) / len(clvs), 4) if clvs else None,
        }
    return out
