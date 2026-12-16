"""Pré-registro: o modelo de cartões acha valor contra a Pinnacle? (protocolo v1)

A tela Odds de valor mostra diferenças de até 14 pontos entre o modelo de cartões e a Pinnacle sem margem. Contra a
casa mais afiada, isso pode ser erro do modelo (árbitro não anunciado, escalação, contagem diferente) ou valor de
verdade. Este protocolo decide com jogos novos, com a regra congelada antes.

Regra congelada:
- mercado principal: cartões no jogo (conta da casa: amarelo 1, vermelho 2; cartão de técnico não conta);
- casa: só a Pinnacle; jogo sem linha de cartões da Pinnacle fica de fora;
- decisão: a última foto antecipada de odds (tirada mais de 1 hora antes do apito) e a projeção do modelo do
  momento (treinada só com jogos anteriores), congeladas até 70 minutos antes do apito;
- entrada: no máximo uma por jogo, a linha e o lado (mais ou menos) de maior diferença entre o modelo e a Pinnacle
  sem margem, só com diferença de 5 pontos ou mais e odd entre 1,40 e 5,00; 1 unidade à odd da foto;
- CLV: odd tomada ÷ odd da Pinnacle na foto de 1 hora antes, mesma linha e lado, menos 1;
- escanteios: mesma regra, só descritivo (não aprova nem reprova nada).

Amostra fixa: as primeiras 300 entradas de cartões com resultado, em ordem de apito. Aprovação: lucro médio por
entrada > 0 com teste t unilateral p < 0,05 E CLV médio > 0. Resultado escondido até 300 e congelado depois; sem isso
até 31/05/2027, inconclusivo.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.evaluation import settlement, stats
from intellisports.models import LineProjection, LiveSnapshot, Match, PrematchOdds, ProtocolRegistration, User, as_utc
from intellisports.services import alerts, lines, notifications
from intellisports.services.leagues import STUDY_LEAGUES
from intellisports.services.observation import ObservationError, protocol_hash

PROTOCOL_KEY = "line_value_cards_v1"  # gitleaks:allow (identificador do protocolo, não é segredo)
TARGET_ENTRIES = 300
ALPHA = 0.05
DEADLINE = datetime(2027, 5, 31, tzinfo=UTC)
FREEZE_BEFORE = timedelta(minutes=70)
SETTLE_AFTER = timedelta(hours=3)  # sem acompanhamento ao vivo: espera o CSV
SETTLE_AFTER_FINAL = timedelta(minutes=15)  # com a foto final do ao vivo: folga para correções da fonte (VAR, cartão)
FINAL_STATUSES = {"FT", "AET", "PEN"}
GIVE_UP_AFTER = timedelta(days=7)  # sem resultado em 7 dias: fica de fora (anotado)
BOOK = "pinnacle"
DECISION_SOURCE = "api_football_early"
CLOSING_SOURCE = "api_football"
PRIMARY = "cards"
MARKETS = ("cards", "corners")

PROTOCOL: dict[str, Any] = {
    "key": PROTOCOL_KEY,
    "version": 1,
    "counts_in_n": True,
    "name": "O modelo de cartões acha valor contra a Pinnacle? (v1)",
    "hypothesis": (
        "Quando o modelo de cartões dá a um lado de uma linha 5 pontos ou mais de chance acima da Pinnacle sem margem, "
        "apostar nesse lado dá lucro depois da margem e bate o preço de fechamento (CLV > 0)."
    ),
    "rule": {
        "markets": {"primary": PRIMARY, "descriptive": "corners"},
        "book": BOOK,
        "min_edge": lines.VALUE_EDGE,
        "odds_range": list(lines.ODDS_RANGE),
        "one_entry_per_game": "a linha e o lado de maior diferença",
        "decision": "última foto antecipada (mais de 1 h antes) e projeção do momento, congeladas até 70 min antes",
        "closing": "foto da Pinnacle de 1 h antes, mesma linha e lado",
        "cards_count": "amarelo 1, vermelho 2; só cartões de jogadores",
    },
    "market": "Cartões no jogo, mais ou menos de uma linha, à odd da Pinnacle da foto de decisão (1 unidade).",
    "sample": (
        f"As primeiras {TARGET_ENTRIES} entradas de cartões com resultado, em ordem de apito, nos jogos com projeção "
        "e linha da Pinnacle depois do registro; uma entrada por jogo, no máximo."
    ),
    "criterion": f"Lucro médio por entrada > 0 (teste t unilateral, p < {ALPHA:.2f}) e CLV médio > 0.",
    "stop_rule": (
        f"Resultado só com {TARGET_ENTRIES} entradas (tamanho fixo). Sem isso até {DEADLINE.date().isoformat()}, "
        "inconclusivo."
    ),
    "note": "Escanteios seguem a mesma regra só como descrição: não aprovam nem reprovam nada.",
    "deadline": DEADLINE.date().isoformat(),
}

SHOTS_KEY = "line_value_shots_on_v1"  # gitleaks:allow (identificador do protocolo, não é segredo)
SHOTS_PROTOCOL: dict[str, Any] = {
    "key": SHOTS_KEY,
    "version": 1,
    "counts_in_n": True,
    "name": "O modelo de chutes no gol acha valor contra a Bet365? (v1)",
    "hypothesis": (
        "Quando o modelo de chutes no gol dá a um lado da linha 5 pontos ou mais de chance acima da Bet365 sem margem, "
        "apostar nesse lado dá lucro depois da margem e bate o preço de fechamento (CLV > 0)."
    ),
    "rule": {
        "markets": {"primary": "shots_on"},
        "book": "bet365",
        "min_edge": lines.VALUE_EDGE,
        "odds_range": list(lines.ODDS_RANGE),
        "one_entry_per_game": "a linha e o lado de maior diferença",
        "decision": "última foto antecipada (mais de 1 h antes) e projeção do momento, congeladas até 70 min antes",
        "closing": "foto da Bet365 de 1 h antes, mesma linha e lado",
        "shots_on_count": "chutes no gol dos dois times pela API-Football (última foto do jogo; sem ela, o CSV)",
    },
    "market": "Chutes no gol no jogo, mais ou menos da linha, à odd da Bet365 da foto de decisão (1 unidade).",
    "sample": (
        f"As primeiras {TARGET_ENTRIES} entradas com resultado, em ordem de apito, nos jogos com projeção e linha da "
        "Bet365 depois do registro; uma entrada por jogo, no máximo."
    ),
    "criterion": f"Lucro médio por entrada > 0 (teste t unilateral, p < {ALPHA:.2f}) e CLV médio > 0.",
    "stop_rule": (
        f"Resultado só com {TARGET_ENTRIES} entradas (tamanho fixo). Sem isso até {DEADLINE.date().isoformat()}, "
        "inconclusivo."
    ),
    "note": (
        "A Bet365 é a única casa com este mercado na fonte, com margem maior que a da Pinnacle. A contagem de chutes "
        "no gol da casa pode diferir da API-Football (bloqueados, trave): se o resultado vier estranho, é a primeira "
        "suspeita."
    ),
    "deadline": DEADLINE.date().isoformat(),
}


TEAM_KEY = "line_value_team_corners_v1"  # gitleaks:allow (identificador do protocolo, não é segredo)
TEAM_PROTOCOL: dict[str, Any] = {
    "key": TEAM_KEY,
    "version": 1,
    "counts_in_n": True,
    "name": "O modelo de escanteios por time acha valor contra a Pinnacle? (v1)",
    "hypothesis": (
        "Quando o modelo de escanteios por time dá a um lado de uma linha (escanteios do mandante ou do visitante) 5 "
        "pontos ou mais de chance acima da Pinnacle sem margem, apostar nesse lado dá lucro depois da margem e bate o "
        "preço de fechamento (CLV > 0)."
    ),
    "rule": {
        "markets": {"primary": ["home_corners", "away_corners"]},
        "book": "pinnacle",
        "min_edge": lines.VALUE_EDGE,
        "odds_range": list(lines.ODDS_RANGE),
        "one_entry_per_game": "a linha e o lado de maior diferença, somando os dois times",
        "decision": "última foto antecipada (mais de 1 h antes) e projeção do momento, congeladas até 70 min antes",
        "closing": "foto da Pinnacle de 1 h antes, mesma linha e lado",
        "corners_count": "escanteios do time pela API-Football (última foto; campo ausente = 0; sem foto, o CSV)",
    },
    "market": (
        "Escanteios do mandante ou do visitante, mais ou menos de uma linha, à odd da Pinnacle da foto de decisão "
        "(1 unidade)."
    ),
    "sample": (
        f"As primeiras {TARGET_ENTRIES} entradas com resultado, em ordem de apito, nos jogos com projeção e linha da "
        "Pinnacle depois do registro; uma entrada por jogo, no máximo, somando os dois times."
    ),
    "criterion": f"Lucro médio por entrada > 0 (teste t unilateral, p < {ALPHA:.2f}) e CLV médio > 0.",
    "stop_rule": (
        f"Resultado só com {TARGET_ENTRIES} entradas (tamanho fixo). Sem isso até {DEADLINE.date().isoformat()}, "
        "inconclusivo."
    ),
    "note": (
        "Boa parte da previsão vem da força relativa, que é informação do próprio mercado: a casa já a precifica. "
        "Valor só existe se o resto do modelo (histórico dos times, mando, chutes) souber algo que a linha não sabe."
    ),
    "deadline": DEADLINE.date().isoformat(),
}


@dataclass(frozen=True)
class Spec:
    """Configuração de um protocolo de valor de linhas: mercado principal, descritivos e casa de referência."""

    key: str
    primary: str
    markets: tuple[str, ...]
    book: str
    protocol: dict[str, Any]
    title: str
    unit: str
    primaries: tuple[str, ...] = ()  # mercados que contam para a amostra (vazio = só `primary`)
    one_per_game: bool = False  # uma entrada por jogo somando os mercados (os dois times)

    def counts(self, market: str) -> bool:
        return market in (self.primaries or (self.primary,))


CARDS = Spec(PROTOCOL_KEY, PRIMARY, MARKETS, BOOK, PROTOCOL, "valor dos cartões contra a Pinnacle", "cartões")
SHOTS = Spec(
    SHOTS_KEY, "shots_on", ("shots_on",), "bet365", SHOTS_PROTOCOL, "valor dos chutes no gol contra a Bet365",
    "chutes no gol",
)  # fmt: skip
TEAM_CORNERS = Spec(
    TEAM_KEY, "home_corners", ("home_corners", "away_corners"), "pinnacle", TEAM_PROTOCOL,
    "valor dos escanteios por time contra a Pinnacle", "escanteios por time",
    primaries=("home_corners", "away_corners"), one_per_game=True,
)  # fmt: skip
SPECS = {CARDS.key: CARDS, SHOTS.key: SHOTS, TEAM_CORNERS.key: TEAM_CORNERS}


def registration(db: Session, user_id: uuid.UUID, spec: Spec = CARDS) -> ProtocolRegistration | None:
    return db.scalar(
        select(ProtocolRegistration).where(
            ProtocolRegistration.user_id == user_id, ProtocolRegistration.key == spec.key
        )
    )


def register(db: Session, user: User, now: datetime, spec: Spec = CARDS) -> ProtocolRegistration:
    if registration(db, user.id, spec) is not None:
        raise ObservationError("already_registered", f"O protocolo do {spec.title} já foi registrado.")
    reg = ProtocolRegistration(
        user_id=user.id,
        key=spec.key,
        registered_at=now,
        protocol=spec.protocol,
        protocol_hash=protocol_hash(spec.protocol),
        result={"decided": {}, "entries": []},
    )
    db.add(reg)
    notifications.notify(
        db,
        user.id,
        "system",
        f"Pré-registro: {spec.title}",
        f"Resultado só com {TARGET_ENTRIES} entradas de {spec.unit}. Soma 1 no N.",
        "/observacao?aba=linhas",
        now,
    )
    db.commit()
    return reg


def _pinnacle_lines(
    row: PrematchOdds | None, market: lines.Market, book: str = BOOK
) -> dict[str, dict[str, float]] | None:
    if row is None:
        return None
    prices = row.prices or {}
    found = (prices.get(market.book_key) or {}).get(book)
    if not found and market.key == "corners" and book == "pinnacle":
        found = (prices.get("pinnacle") or {}).get("corners_lines")
    return found or None


def decide(db: Session, match: Match, market: lines.Market, house: str = BOOK) -> dict[str, Any] | None:
    """A entrada do jogo neste mercado, ou None (sem projeção, sem linha da casa ou sem valor)."""
    proj = db.get(LineProjection, (match.id, market.key))
    book = _pinnacle_lines(db.get(PrematchOdds, (match.id, DECISION_SOURCE)), market, house)
    if proj is None or book is None:
        return None
    options = [p for p in lines.picks(lines.ladder(proj.lam, proj.alpha, book, market.lines)) if p["value"]]
    if not options:
        return None
    best = max(options, key=lambda p: p["edge"])
    return {
        "match_id": match.id,
        "market": market.key,
        "kickoff": as_utc(match.kickoff_utc).isoformat(),
        "line": best["line"],
        "side": best["side"],
        "odd": best["odd"],
        "model": best["model"],
        "market_prob": best["market_prob"],
        "edge": best["edge"],
        "lam": round(proj.lam, 3),
    }


def freeze(db: Session, reg: ProtocolRegistration, now: datetime) -> int:
    """Congela a decisão dos jogos que começam em até 70 minutos (cada jogo uma vez). Devolve quantos decidiu."""
    spec = SPECS[reg.key]
    state: dict[str, Any] = dict(reg.result or {})
    decided: dict[str, Any] = dict(state.get("decided") or {})
    entries = list(state.get("entries") or [])
    soon = db.scalars(
        select(Match).where(
            Match.status == "scheduled",
            Match.league.in_(STUDY_LEAGUES),
            Match.kickoff_utc > max(now, as_utc(reg.registered_at)),
            Match.kickoff_utc <= now + FREEZE_BEFORE,
        )
    ).all()
    count = 0
    for match in soon:
        if str(match.id) in decided:
            continue
        picked = [e for e in (decide(db, match, lines.MARKETS[k], spec.book) for k in spec.markets) if e]
        if spec.one_per_game and picked:
            picked = [max(picked, key=lambda e: e["edge"])]
        decided[str(match.id)] = [e["market"] for e in picked]
        entries.extend({**e, "decided_at": now.isoformat()} for e in picked)
        count += 1
    if count:
        state.update(decided=decided, entries=entries)
        reg.result = state
        db.commit()
    return count


def live_final(db: Session, match_id: int) -> tuple[LiveSnapshot | None, bool]:
    """A última foto do ao vivo e se ela é a final (FT, AET ou PEN).

    Contagem de liquidação só sai de fonte final: a foto final do ao vivo ou o CSV do football-data. Uma foto parada
    no meio do jogo (coletor travado, acompanhamento encerrado antes do apito, status "PST") nunca liquida: até
    12/12/2026 ela liquidava, e 15 jogos de 27/11 a 05/12 ficaram com contagens do minuto 28 ao 90 (correção autorizada
    pelo usuário em 12/12/2026)."""
    snap = _last_snapshot(db, match_id)
    return snap, snap is not None and snap.status in FINAL_STATUSES


def _total(db: Session, match: Match, market: str, live: bool = False) -> int | None:
    """Contagem do mercado. Para liquidar, só de fonte final; `live=True` aceita a foto do momento (exibição ao vivo
    e o "já decidido" das entradas, que não conta na amostra até o apito final)."""
    snap, final = live_final(db, match.id)
    final = final or live
    stats = (snap.stats or {}) if final and snap is not None else None
    if market in ("home_corners", "away_corners"):
        side = "home" if market == "home_corners" else "away"
        if stats is not None:
            return int(stats.get(side, {}).get("corners", 0) or 0)
        value = getattr(match, f"{side}_corners")
        return int(value) if value is not None else None
    if market == "shots_on":
        if stats is not None:
            return sum(int(stats.get(side, {}).get("shots_on", 0) or 0) for side in ("home", "away"))
        counted = lines.MARKETS["shots_on"].count(match)
        return sum(counted) if counted else None
    if market == "cards":
        events = alerts._card_events(db, match.id) if final or snap is None else []  # parada: eventos incompletos
        if events:
            return alerts.card_points(events)
        counted = lines.MARKETS["cards"].count(match)
        if counted:
            return sum(counted)
        return 0 if alerts.no_cards_at_final(db, match.id) else None
    if match.home_corners is not None and match.away_corners is not None:
        return match.home_corners + match.away_corners
    if stats is None:
        return None
    return sum(int(stats.get(side, {}).get("corners", 0) or 0) for side in ("home", "away"))


def _last_snapshot(db: Session, match_id: int) -> LiveSnapshot | None:
    return db.scalars(
        select(LiveSnapshot)
        .where(LiveSnapshot.match_id == match_id, LiveSnapshot.source == "api_football")
        .order_by(LiveSnapshot.captured_at.desc())
        .limit(1)
    ).first()


def _closing_odd(db: Session, entry: dict[str, Any], house: str = BOOK) -> float | None:
    book = _pinnacle_lines(
        db.get(PrematchOdds, (entry["match_id"], CLOSING_SOURCE)), lines.MARKETS[entry["market"]], house
    )
    quote = (book or {}).get(f"{entry['line']:g}")
    return float(quote[entry["side"]]) if quote else None


def _ready(db: Session, match: Match, kickoff: datetime, now: datetime) -> bool:
    """Pronto para liquidar: 15 min depois da foto final do ao vivo; sem ela, 3 h depois do apito (CSV)."""
    snap = _last_snapshot(db, match.id)
    if snap is not None and snap.status in FINAL_STATUSES:
        return now >= as_utc(snap.captured_at) + SETTLE_AFTER_FINAL
    return now >= kickoff + SETTLE_AFTER


def settle(db: Session, reg: ProtocolRegistration, now: datetime) -> int:
    """Liquida as entradas de jogos encerrados (lucro à odd tomada e CLV contra a foto de 1 hora antes)."""
    spec = SPECS[reg.key]
    state: dict[str, Any] = dict(reg.result or {})
    # Cópia de cada entrada: alterar os dicionários do próprio `reg.result` deixaria o valor "novo" igual ao antigo
    # e o SQLAlchemy não gravaria nada (a liquidação contava, mas não salvava).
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
        snap = _last_snapshot(db, match.id)
        final = snap is not None and snap.status in FINAL_STATUSES  # o calendário das ligas atualiza de hora em hora
        if (match.status != "finished" and not final) or not _ready(db, match, kickoff, now):
            if not final and snap is not None and "early_profit" not in entry:
                # Ao vivo: o que já está garantido aparece na hora (contagens só sobem: no "mais", o ganho máximo; no
                # "menos", a perda). Não conta na amostra: só a liquidação no apito final, que confere de novo, conta.
                total = _total(db, match, entry["market"], live=True)
                if total is not None:
                    now_profit = settlement.profit("ou", entry["line"], entry["side"], entry["odd"], total, 0)
                    won = entry["side"] == "over" and now_profit == entry["odd"] - 1.0
                    lost = entry["side"] == "under" and now_profit == -1.0
                    if won or lost:
                        entry["early_profit"] = round(now_profit, 4)
                        entry["decided_minute"] = int(snap.minute or 0)
                        entry["live_total"] = total
                        changed += 1
            continue
        total = _total(db, match, entry["market"])
        if total is None:
            if now > kickoff + GIVE_UP_AFTER:
                entry["void"] = "sem resultado em 7 dias"
                changed += 1
            continue
        entry["total"] = total
        entry["profit"] = round(settlement.profit("ou", entry["line"], entry["side"], entry["odd"], total, 0), 4)
        closing = _closing_odd(db, entry, spec.book)
        entry["closing_odd"] = closing
        entry["clv"] = round(entry["odd"] / closing - 1, 4) if closing else None
        changed += 1
    if changed:
        state["entries"] = entries
        reg.result = state
        db.commit()
    return changed


def evaluate(entries: list[dict[str, Any]], complete: bool) -> dict[str, Any]:
    profits = np.array([e["profit"] for e in entries], dtype=float)
    clvs = np.array([e["clv"] for e in entries if e.get("clv") is not None], dtype=float)
    n = len(entries)
    tested = stats.mean_test(profits) if n >= 3 else None
    ci = stats.bootstrap_ratio_ci(profits, np.ones(n)) if n >= 10 else None
    clv_mean = float(clvs.mean()) if len(clvs) else None
    if not complete:
        verdict = "inconclusive"
    elif tested is not None and tested[1] < ALPHA and clv_mean is not None and clv_mean > 0:
        verdict = "approved"
    else:
        verdict = "rejected"
    return {
        "entries": n,
        "won": int(sum(1 for e in entries if e["profit"] > 0)),
        "hit_rate": round(sum(1 for e in entries if e["profit"] > 0) / n, 3) if n else None,
        "model_prob": round(float(np.mean([e["model"] for e in entries])), 3) if n else None,
        "market_prob": round(float(np.mean([e["market_prob"] for e in entries])), 3) if n else None,
        "roi": round(float(profits.mean()), 4) if n else None,
        "roi_ci": [round(ci[0], 4), round(ci[1], 4)] if ci else None,
        "p_value": round(tested[1], 4) if tested else None,
        "clv": round(clv_mean, 4) if clv_mean is not None else None,
        "clv_entries": int(len(clvs)),
        "verdict": verdict,
    }


def run(db: Session, now: datetime) -> str:
    """Tarefa periódica: congela as decisões e liquida, para cada usuário que registrou o protocolo."""
    regs = db.scalars(
        select(ProtocolRegistration).where(
            ProtocolRegistration.key.in_(list(SPECS)), ProtocolRegistration.finished_at.is_(None)
        )
    ).all()
    if not regs:
        return "protocolo não registrado"
    frozen = settled = 0
    for reg in regs:
        frozen += freeze(db, reg, now)
        settled += settle(db, reg, now)
    return f"{frozen} jogos decididos, {settled} entradas liquidadas"


def section(db: Session, user_id: uuid.UUID, now: datetime, spec: Spec = CARDS) -> dict[str, Any]:
    reg = registration(db, user_id, spec)
    if reg is None:
        return {"registered": False, "protocol": spec.protocol}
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
    done = sorted(
        (e for e in entries if spec.counts(e["market"]) and "profit" in e),
        key=lambda e: (e["kickoff"], e["match_id"]),
    )
    view: dict[str, Any] = {
        "games": len(state.get("decided") or {}),
        "pending": sum(1 for e in entries if spec.counts(e["market"]) and "profit" not in e and not e.get("void")),
        "collected": min(len(done), TARGET_ENTRIES),
        "corners_entries": sum(1 for e in entries if e["market"] == "corners" and "profit" in e),
        "ready": False,
        "result": None,
    }
    complete = len(done) >= TARGET_ENTRIES
    if not complete and now < DEADLINE:
        return {**base, **view}  # sem espiar
    corners = [e for e in entries if e["market"] == "corners" and "profit" in e]
    view.update(
        ready=True,
        result=evaluate(done[:TARGET_ENTRIES], complete),
        corners=evaluate(corners, True) if corners and "corners" in spec.markets else None,
        frozen_at=now.isoformat(),
    )
    reg.result, reg.finished_at = {**state, "final": view}, now
    db.commit()
    return {**base, **view}
