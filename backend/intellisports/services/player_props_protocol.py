"""Pré-registro: o modelo de chutes do jogador acha valor contra a Bet365? (protocolo v1, 01/12/2026)

O modelo de props (`forecasting/player_props.py`) prevê os chutes de cada jogador melhor que a média da posição e é
bem calibrado fora da amostra (seção 39). Isso não diz nada sobre a casa: este protocolo decide com jogos novos.

Regra congelada:
- mercado: chutes do jogador, "N ou mais" (N de 1 a 4), na Bet365 (única casa com o mercado na fonte);
- decisão: a última foto antecipada de odds (mais de 1 hora antes do apito) e a projeção do modelo **sem a
  escalação** (como foi avaliado), congeladas até 70 minutos antes do apito. Como a casa devolve a aposta de quem
  não entra em campo, a chance usada é a de chegar a N chutes **se ele jogar** (a do modelo ÷ a chance de jogar);
- a casa só mostra o lado "sim", então a margem de cada linha não sai das odds: a entrada exige valor esperado pelo
  modelo de 10% ou mais (chance × odd − 1 ≥ 0,10), odd entre 1,40 e 5,00;
- no máximo uma entrada por jogo (a de maior valor esperado); 1 unidade à odd da foto;
- jogador que não entra em campo: aposta devolvida (regra da casa), fica de fora da amostra;
- CLV: odd tomada ÷ odd da Bet365 na foto de 1 hora antes, mesmo jogador e linha, menos 1.

Amostra fixa: as primeiras 300 entradas com resultado, em ordem de apito. Aprovação: lucro médio por entrada > 0 com
teste t unilateral p < 0,05 E CLV médio > 0. Resultado de cada entrada e o total lacrados até 300; sem isso até
31/05/2027, inconclusivo. Soma 1 no N.
"""

import unicodedata
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.models import Match, PlayerMatchStat, PrematchOdds, ProtocolRegistration, User, as_utc
from intellisports.services import notifications
from intellisports.services.line_value_protocol import evaluate
from intellisports.services.observation import ObservationError, protocol_hash

PROTOCOL_KEY = "player_shots_value_v1"  # gitleaks:allow (identificador do protocolo, não é segredo)
TARGET_ENTRIES = 300
DEADLINE = datetime(2027, 5, 31, tzinfo=UTC)
FREEZE_BEFORE = timedelta(minutes=70)
SETTLE_AFTER = timedelta(hours=3)
GIVE_UP_AFTER = timedelta(days=7)
BOOK = "bet365"
DECISION_SOURCE = "api_football_early"
CLOSING_SOURCE = "api_football"
MIN_EV = 0.10
ODDS_RANGE = (1.40, 5.00)
THRESHOLDS = (1, 2, 3, 4)

PROTOCOL: dict[str, Any] = {
    "key": PROTOCOL_KEY,
    "version": 1,
    "counts_in_n": True,
    "name": "O modelo de chutes do jogador acha valor contra a Bet365? (v1)",
    "hypothesis": (
        "Quando o modelo de props dá a um jogador chance de N ou mais chutes com valor esperado de 10% ou mais à odd "
        "da Bet365, apostar nessa linha dá lucro e bate o preço de fechamento (CLV > 0)."
    ),
    "decision": (
        "Foto antecipada de odds (mais de 1 h antes do apito) e projeção sem a escalação, congeladas até 70 min antes; "
        "chance usada: a de chegar a N chutes se o jogador entrar (a casa devolve se não entrar); "
        "chutes do jogador N ou mais (N de 1 a 4), Bet365; valor esperado (chance × odd − 1) de 10% ou mais e odd de "
        "1,40 a 5,00; uma entrada por jogo, a de maior valor esperado; 1 unidade. Jogador que não entra: devolvida."
    ),
    "clv": "Odd tomada ÷ odd da Bet365 na foto de 1 hora antes (mesmo jogador e linha) − 1.",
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


def _book_lines(row: PrematchOdds | None) -> dict[str, dict[str, float]]:
    if row is None:
        return {}
    return ((row.prices or {}).get("player_shots_books") or {}).get(BOOK) or {}


def decide(db: Session, match: Match) -> dict[str, Any] | None:
    from intellisports.services import player_props  # tardia: pesado (lê o histórico de cada jogador)

    book = _book_lines(db.get(PrematchOdds, (match.id, DECISION_SOURCE)))
    if not book:
        return None
    view = player_props.match_players(db, match.id) or {}
    options = []
    for player in view.get("players", []):
        proj = (player.get("props") or {}).get("shots")
        if not proj:
            continue
        name = next((n for n in book if same_player(player["name"], n)), None)
        if name is None:
            continue
        for n in THRESHOLDS:
            odd = book[name].get(str(n))
            overall = proj["lines"].get(f"{n - 0.5:g}")
            plays = (proj.get("p_start") or 0) + (proj.get("p_sub") or 0)
            if odd is None or overall is None or plays <= 0 or not (ODDS_RANGE[0] <= odd <= ODDS_RANGE[1]):
                continue
            # A casa devolve se ele não entra: a chance que importa é a de chegar a N chutes se jogar.
            chance = min(1.0, overall / plays)
            ev = chance * odd - 1
            if ev >= MIN_EV:
                options.append({
                    "match_id": match.id, "market": "player_shots", "kickoff": as_utc(match.kickoff_utc).isoformat(),
                    "player_id": player["player_id"], "player": player["name"], "book_name": name, "threshold": n,
                    "selection_label": f"{player['name']}: {n} ou mais chutes", "odd": odd,
                    "model": round(chance, 4), "market_prob": round(1 / odd, 4), "edge": round(ev, 4),
                    "p_start": proj["p_start"],
                })  # fmt: skip
    return max(options, key=lambda o: o["edge"]) if options else None


def freeze(db: Session, reg: ProtocolRegistration, now: datetime) -> int:
    state: dict[str, Any] = dict(reg.result or {})
    decided: dict[str, Any] = dict(state.get("decided") or {})
    entries = list(state.get("entries") or [])
    soon = db.scalars(
        select(Match).where(
            Match.status == "scheduled",
            Match.kickoff_utc > max(now, as_utc(reg.registered_at)),
            Match.kickoff_utc <= now + FREEZE_BEFORE,
        )
    ).all()
    count = 0
    for match in soon:
        if str(match.id) in decided:
            continue
        entry = decide(db, match)
        decided[str(match.id)] = entry["player_id"] if entry else None
        if entry:
            entries.append({**entry, "decided_at": now.isoformat()})
        count += 1
    if count:
        state.update(decided=decided, entries=entries)
        reg.result = state
        db.commit()
    return count


def _closing_odd(db: Session, entry: dict[str, Any]) -> float | None:
    book = _book_lines(db.get(PrematchOdds, (entry["match_id"], CLOSING_SOURCE)))
    lines = book.get(entry["book_name"]) or {}
    odd = lines.get(str(entry["threshold"]))
    return float(odd) if odd else None


def settle(db: Session, reg: ProtocolRegistration, now: datetime) -> int:
    """Liquida pelos números do jogador no jogo (tabela por jogador, preenchida a cada 6 h)."""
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
        mine = next((r for r in rows if r.player_id == entry["player_id"]), None)
        if mine is None:
            entry["void"] = "jogador não entrou em campo (a casa devolve)"
            changed += 1
            continue
        shots = int(mine.shots or 0) if any(r.shots is not None for r in rows) else None
        if shots is None:
            entry["void"] = "a fonte não mediu os chutes deste jogo"
            changed += 1
            continue
        entry["total"] = shots
        entry["profit"] = round(entry["odd"] - 1 if shots >= entry["threshold"] else -1.0, 4)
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
    regs = db.scalars(
        select(ProtocolRegistration).where(
            ProtocolRegistration.key == PROTOCOL_KEY, ProtocolRegistration.finished_at.is_(None)
        )
    ).all()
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
