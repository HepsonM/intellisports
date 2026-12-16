"""Pré-registro: o modelo de chutes do jogador acha valor contra a Bet365? (protocolo v1, 01/12/2026)

O modelo de props (`forecasting/player_props.py`) prevê os chutes de cada jogador melhor que a média da posição e é
bem calibrado fora da amostra (seção 39), também com o titular confirmado e pela vaga (titular + quem entra no lugar
dele). Isso não diz nada sobre a casa: este protocolo decide com jogos novos.

Regras da casa que o protocolo segue (páginas de ajuda da Bet365, pesquisa de 01/12/2026): aposta em jogador que não
começa jogando é devolvida; com "Sub On Play On", se o titular sai, os chutes de quem entra no lugar dele contam.

Regra congelada:
- mercado: chutes do jogador, "N ou mais" (N de 1 a 4), na Bet365 (única casa com o mercado na fonte);
- decisão: depois da escalação oficial (buscada a partir de 50 min antes do apito), com a foto de odds tirada logo
  depois dela; só titulares confirmados; chance pela vaga (`project_slot`: o ritmo dele nos minutos típicos dele e o
  da média da posição no resto dos 93 minutos);
- a casa só mostra o lado "sim", então a margem de cada linha não sai das odds: a entrada exige valor esperado pelo
  modelo de 10% ou mais (chance × odd − 1 ≥ 0,10), odd entre 1,40 e 5,00;
- no máximo uma entrada por jogo (a de maior valor esperado); 1 unidade à odd da foto;
- liquidação pela vaga: chutes do titular + os do reserva que entrou no lugar dele (pareados pelos minutos; expulso não
  tem substituto). Titular que acabou não começando: devolvida;
- CLV: odd tomada ÷ odd da Bet365 na foto de ~5 min antes do apito (mesmo jogador e linha), menos 1.

Amostra fixa: as primeiras 300 entradas com resultado, em ordem de apito. Aprovação: lucro médio por entrada > 0 com
teste t unilateral p < 0,05 E CLV médio > 0. Resultado de cada entrada e o total lacrados até 300; sem isso até
31/05/2027, inconclusivo. Soma 1 no N.
"""

import logging
import unicodedata
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.forecasting.player_props import pair_substitutions
from intellisports.models import Match, PlayerMatchStat, PrematchOdds, ProtocolRegistration, User, as_utc
from intellisports.services import notifications
from intellisports.services.leagues import STUDY_LEAGUES
from intellisports.services.line_value_protocol import evaluate
from intellisports.services.observation import ObservationError, protocol_hash

logger = logging.getLogger("intellisports.player_props_protocol")

PROTOCOL_KEY = "player_shots_value_v1"  # gitleaks:allow (identificador do protocolo, não é segredo)
TARGET_ENTRIES = 300
DEADLINE = datetime(2027, 5, 31, tzinfo=UTC)
SETTLE_AFTER = timedelta(hours=3)
GIVE_UP_AFTER = timedelta(days=7)
BOOK = "bet365"
DECISION_SOURCE = "api_football_lineup"  # live_feed.LINEUP_SOURCE
CLOSING_SOURCE = "api_football_close"  # live_feed.CLOSE_SOURCE
MIN_EV = 0.10
ODDS_RANGE = (1.40, 5.00)
THRESHOLDS = (1, 2, 3, 4)

PROTOCOL: dict[str, Any] = {
    "key": PROTOCOL_KEY,
    "version": 1,
    "counts_in_n": True,
    "name": "O modelo de chutes do jogador acha valor contra a Bet365? (v1)",
    "hypothesis": (
        "Com a escalação confirmada, quando o modelo de props dá a um titular (pela vaga) chance de N ou mais chutes "
        "com valor esperado de 10% ou mais à odd da Bet365, apostar nessa linha dá lucro e bate o preço de "
        "fechamento (CLV > 0)."
    ),
    "decision": (
        "Depois da escalação oficial, com a foto de odds tirada logo depois dela; só titulares confirmados; chance "
        "pela vaga (titular + substituto típico da posição até 93 min); chutes do jogador N ou mais (N de 1 a 4), "
        "Bet365; valor esperado (chance × odd − 1) de 10% ou mais e odd de 1,40 a 5,00; uma entrada por jogo, a de "
        "maior valor esperado; 1 unidade."
    ),
    "settlement": (
        "Pela vaga (regra Sub On Play On): chutes do titular + os do reserva que entrou no lugar dele, pareados pelos "
        "minutos; titular que acabou não começando: devolvida."
    ),
    "clv": "Odd tomada ÷ odd da Bet365 na foto de ~5 min antes do apito (mesmo jogador e linha) − 1.",
    "criterion": (
        "Nas primeiras 300 entradas com resultado: lucro médio por entrada > 0 com teste t unilateral p < 0,05 e CLV "
        "médio > 0."
    ),
    "stop_rule": "300 entradas com resultado ou 31/05/2027 (inconclusivo); resultado lacrado até lá.",
    "note": "A casa só mostra o lado 'sim': a margem não é removida, por isso a folga de 10% de valor esperado.",
    "deadline": DEADLINE.date().isoformat(),
}


def registration(db: Session, user_id: uuid.UUID) -> ProtocolRegistration | None:
    return db.scalar(
        select(ProtocolRegistration).where(
            ProtocolRegistration.user_id == user_id, ProtocolRegistration.key == PROTOCOL_KEY
        )
    )


def register(db: Session, user: User, now: datetime) -> ProtocolRegistration:
    if registration(db, user.id) is not None:
        raise ObservationError("already_registered", "O protocolo dos chutes do jogador já foi registrado.")
    reg = ProtocolRegistration(
        user_id=user.id,
        key=PROTOCOL_KEY,
        registered_at=now,
        protocol=PROTOCOL,
        protocol_hash=protocol_hash(PROTOCOL),
        result={"decided": {}, "entries": []},
    )
    db.add(reg)
    notifications.notify(
        db, user.id, "system", "Pré-registro: chutes do jogador contra a Bet365",
        f"Resultado só com {TARGET_ENTRIES} entradas. Soma 1 no N.", "/estudos/estudo?k=player_shots", now,
    )  # fmt: skip
    db.commit()
    return reg


# Letras que o NFD não decompõe (Ł, Ø, Đ...): sem isso, "Ł. Fabiański" perde a inicial.
_LETTERS = str.maketrans({"ł": "l", "Ł": "L", "ø": "o", "Ø": "O", "đ": "d", "Đ": "D", "ß": "ss", "æ": "ae", "Æ": "AE",
                          "ı": "i"})  # fmt: skip


def _norm(name: str) -> str:
    plain = unicodedata.normalize("NFD", name.translate(_LETTERS)).encode("ascii", "ignore").decode()
    return " ".join(plain.lower().replace(".", " ").replace("-", " ").split())


def same_player(ours: str, theirs: str) -> bool:
    """ "A. Ouattara" × "Ali Ouattara": mesmo sobrenome e mesma inicial (ou o nome inteiro igual)."""
    a, b = _norm(ours).split(), _norm(theirs).split()
    if not a or not b:
        return False
    if a == b:
        return True
    return a[-1] == b[-1] and a[0][0] == b[0][0]


def find_in_book(names: list[str], book: dict[str, Any], unique_surname: bool) -> str | None:
    """O nome da casa para um jogador nosso (conferido em Coventry × Ipswich, 01/12/2026):

    1. mesmo sobrenome e inicial ("A. Ouattara" × "Ali Ouattara");
    2. nome de uma palavra só dentro do nome da casa ("Emersonn" × "Emersonn Silva");
    3. sobrenome composto na casa ("J. Philogene" × "Jaden Philogene-Bidace");
    4. sobrenome único na casa e entre os titulares do jogo, com prenome diferente na fonte ("A. Fatawu" ×
       "Issahaku Fatawu"); `unique_surname` diz se nenhum outro titular do jogo tem o mesmo sobrenome.
    """
    ours = [_norm(n).split() for n in names if n and _norm(n)]
    theirs = {n: _norm(n).split() for n in book}
    theirs = {n: t for n, t in theirs.items() if t}
    for n in book:
        if any(same_player(x, n) for x in names if x):
            return n
    for o in ours:
        if len(o) == 1:
            found = [n for n, t in theirs.items() if o[0] in t]
            if len(found) == 1:
                return found[0]
    for o in ours:
        if len(o) > 1:
            found = [n for n, t in theirs.items() if o[-1] in t[1:] and t[0][0] == o[0][0]]
            if len(found) == 1:
                return found[0]
    if unique_surname:
        for o in ours:
            found = [n for n, t in theirs.items() if o[-1] in t[1:]]
            if len(found) == 1:
                return found[0]
    return None


def _book_lines(row: PrematchOdds | None) -> dict[str, dict[str, float]]:
    if row is None:
        return {}
    return ((row.prices or {}).get("player_shots_books") or {}).get(BOOK) or {}


def decide(db: Session, match: Match, row: PrematchOdds | None = None) -> dict[str, Any] | None:
    """A entrada do jogo (ou None), pela foto tirada logo depois da escalação."""
    from intellisports.services import player_props  # tardia: pesado (lê o histórico de cada jogador)

    row = row or db.get(PrematchOdds, (match.id, DECISION_SOURCE))
    book = _book_lines(row)
    lineup = ((row.prices or {}).get("lineup") or {}) if row is not None else {}
    starters = {int(p) for side in ("home", "away") for p in lineup.get(side) or []}
    if not book or not starters:
        return None
    view = player_props.match_players(db, match.id) or {}
    options = []
    lineup_names = lineup.get("names", {})
    surnames = [(_norm(lineup_names.get(str(p)) or "").split() or [""])[-1] for p in starters]
    for player in view.get("players", []):
        proj = (player.get("slot") or {}).get("shots")
        if player["player_id"] not in starters or not proj:
            continue
        # O nome da escalação é o mesmo da casa com mais frequência que o do histórico ("A. Ouattara").
        names = [player["name"], lineup_names.get(str(player["player_id"])) or ""]
        surname = (_norm(names[1] or names[0]).split() or [""])[-1]
        book_name = find_in_book(names, book, surnames.count(surname) <= 1)
        if book_name is None:
            continue
        for n in THRESHOLDS:
            odd = book[book_name].get(str(n))
            chance = proj["lines"].get(f"{n - 0.5:g}")
            if odd is None or chance is None or not (ODDS_RANGE[0] <= odd <= ODDS_RANGE[1]):
                continue
            ev = chance * odd - 1
            if ev >= MIN_EV:
                options.append({
                    "match_id": match.id, "market": "player_shots", "kickoff": as_utc(match.kickoff_utc).isoformat(),
                    "player_id": player["player_id"], "player": player["name"], "book_name": book_name,
                    "side": player["side"], "threshold": n,
                    "selection_label": f"{player['name']}: {n} ou mais chutes (pela vaga)", "odd": odd,
                    "model": round(chance, 4), "market_prob": round(1 / odd, 4), "edge": round(ev, 4),
                    "odds_at": as_utc(row.captured_at).isoformat() if row is not None else None,
                })  # fmt: skip
    return max(options, key=lambda o: o["edge"]) if options else None


def _decide_into(db: Session, reg: ProtocolRegistration, match: Match, row: PrematchOdds, now: datetime) -> bool:
    state: dict[str, Any] = dict(reg.result or {})
    decided: dict[str, Any] = dict(state.get("decided") or {})
    if str(match.id) in decided or as_utc(row.captured_at) < as_utc(reg.registered_at):
        return False
    if now >= as_utc(match.kickoff_utc):  # decisão só antes do apito
        return False
    entry = decide(db, match, row)
    decided[str(match.id)] = entry["player_id"] if entry else None
    entries = list(state.get("entries") or [])
    if entry:
        entries.append({**entry, "decided_at": now.isoformat()})
    state.update(decided=decided, entries=entries)
    reg.result = state
    db.commit()
    return True


def _active(db: Session) -> list[ProtocolRegistration]:
    return list(
        db.scalars(
            select(ProtocolRegistration).where(
                ProtocolRegistration.key == PROTOCOL_KEY, ProtocolRegistration.finished_at.is_(None)
            )
        )
    )


def decide_safely(db: Session, match: Match, now: datetime) -> None:
    """Chamado pelo coletor logo depois de gravar a escalação; um erro aqui não derruba a coleta."""
    try:
        row = db.get(PrematchOdds, (match.id, DECISION_SOURCE))
        if row is None:
            return
        for reg in _active(db):
            _decide_into(db, reg, match, row, now)
    except Exception:  # noqa: BLE001
        db.rollback()
        logger.exception("decisão dos chutes do jogador falhou", extra={"match_id": match.id})


def freeze(db: Session, reg: ProtocolRegistration, now: datetime) -> int:
    """Reserva: decide os jogos com escalação gravada que o coletor não chegou a decidir (ainda antes do apito)."""
    rows = db.execute(
        select(Match, PrematchOdds)
        .join(PrematchOdds, PrematchOdds.match_id == Match.id)
        .where(
            PrematchOdds.source == DECISION_SOURCE,
            PrematchOdds.captured_at >= reg.registered_at,
            Match.status == "scheduled",
            Match.league.in_(STUDY_LEAGUES),
            Match.kickoff_utc > now,
        )
    ).all()
    # Desde 02/12 todo jogo acompanhado tem a escalação gravada; só os com chutes de jogador na Bet365 contam aqui.
    return sum(int(_decide_into(db, reg, match, row, now)) for match, row in rows if _book_lines(row))


def _closing_odd(db: Session, entry: dict[str, Any]) -> float | None:
    book = _book_lines(db.get(PrematchOdds, (entry["match_id"], CLOSING_SOURCE)))
    lines = book.get(entry["book_name"]) or {}
    odd = lines.get(str(entry["threshold"]))
    return float(odd) if odd else None


def slot_total(rows: list[PlayerMatchStat], player_id: int, stat: str = "shots") -> tuple[int, int | None] | None:
    """(total da vaga na estatística, reserva que entrou no lugar) ou None se ele não começou jogando."""
    mine = next((r for r in rows if r.player_id == player_id), None)
    if mine is None or not mine.starter:
        return None
    team = [r for r in rows if r.team_api_id == mine.team_api_id and (r.minutes or 0) > 0]
    starters = [(r.player_id, float(r.minutes or 0)) for r in team if r.starter and not (r.red or 0)]
    subs = [(r.player_id, float(r.minutes or 0)) for r in team if not r.starter]
    sub_id = pair_substitutions(starters, subs).get(player_id)
    sub = next((r for r in team if r.player_id == sub_id), None)
    own = int(getattr(mine, stat) or 0)
    return own + (int(getattr(sub, stat) or 0) if sub is not None else 0), sub_id


def slot_shots(rows: list[PlayerMatchStat], player_id: int) -> tuple[int, int | None] | None:
    return slot_total(rows, player_id, "shots")


def settle(db: Session, reg: ProtocolRegistration, now: datetime) -> int:
    """Liquida pela vaga com os números por jogador do jogo (tabela preenchida a cada 6 h)."""
    state: dict[str, Any] = dict(reg.result or {})
    entries = [dict(e) for e in state.get("entries") or []]
    changed = 0
    for entry in entries:
        if "profit" in entry or entry.get("void"):
            continue
        match = db.get(Match, entry["match_id"])
        kickoff = datetime.fromisoformat(entry["kickoff"])
        if match is None or match.status in ("cancelled", "postponed"):
            entry["void"] = "jogo cancelado ou adiado"
            changed += 1
            continue
        if match.status != "finished" or now < kickoff + SETTLE_AFTER:
            continue
        rows = list(db.scalars(select(PlayerMatchStat).where(PlayerMatchStat.match_id == match.id)))
        if not rows:  # números por jogador ainda não chegaram
            if now > kickoff + GIVE_UP_AFTER:
                entry["void"] = "sem números do jogador em 7 dias"
                changed += 1
            continue
        if not any(r.shots is not None for r in rows):
            entry["void"] = "a fonte não mediu os chutes deste jogo"
            changed += 1
            continue
        slot = slot_shots(rows, entry["player_id"])
        if slot is None:
            entry["void"] = "jogador não começou jogando (a casa devolve)"
            changed += 1
            continue
        entry["total"], entry["sub_player_id"] = slot
        entry["profit"] = round(entry["odd"] - 1 if slot[0] >= entry["threshold"] else -1.0, 4)
        closing = _closing_odd(db, entry)
        entry["closing_odd"] = closing
        entry["clv"] = round(entry["odd"] / closing - 1, 4) if closing else None
        changed += 1
    if changed:
        state["entries"] = entries
        reg.result = state
        db.commit()
    return changed


def run(db: Session, now: datetime) -> str:
    regs = _active(db)
    if not regs:
        return "protocolo não registrado"
    frozen = settled = 0
    for reg in regs:
        frozen += freeze(db, reg, now)
        settled += settle(db, reg, now)
    return f"{frozen} jogos decididos, {settled} entradas liquidadas"


def section(db: Session, user_id: uuid.UUID, now: datetime) -> dict[str, Any]:
    reg = registration(db, user_id)
    if reg is None:
        return {"registered": False, "protocol": PROTOCOL}
    base: dict[str, Any] = {
        "registered": True,
        "registered_at": as_utc(reg.registered_at).isoformat(),
        "protocol_hash": reg.protocol_hash,
        "protocol": reg.protocol,
        "target": TARGET_ENTRIES,
    }
    if reg.finished_at is not None:
        return {**base, **(reg.result or {}).get("final", {})}
    state = reg.result or {}
    entries = state.get("entries") or []
    done = sorted((e for e in entries if "profit" in e), key=lambda e: (e["kickoff"], e["match_id"]))
    view: dict[str, Any] = {
        "games": len(state.get("decided") or {}),
        "pending": sum(1 for e in entries if "profit" not in e and not e.get("void")),
        "collected": min(len(done), TARGET_ENTRIES),
        "ready": False,
        "result": None,
    }
    complete = len(done) >= TARGET_ENTRIES
    if not complete and now < DEADLINE:
        return {**base, **view}  # sem espiar
    view.update(ready=True, result=evaluate(done[:TARGET_ENTRIES], complete), frozen_at=now.isoformat())
    reg.result, reg.finished_at = {**state, "final": view}, now
    db.commit()
    return {**base, **view}
