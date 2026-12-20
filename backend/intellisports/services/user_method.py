"""Método do usuário no Diário pré-live: histórico jogo a jogo pelos últimos 10 jogos (pedido de 12/12/2026).

O usuário discordou de confiar na odd ajustada ("cada ano é um ano"; "tem que olhar histórico jogo a jogo"). Os
analistas mediram a ideia no mesmo dia (projeção pelos últimos 5 ou 10 jogos contra a Pinnacle em gols, chutes,
escanteios e cartões; ~24 variações): nenhuma acrescentou à casa. Em vez de decidir pelo passado, o método roda daqui
para frente, em jogos novos, com a regra congelada abaixo e o próprio critério de aprovação.

Regra (fixa):
- **Projeção do total** (gols, escanteios, cartões na conta da casa, chutes no gol): últimos 10 jogos do mandante em
  casa e do visitante fora, só jogos anteriores ao apito. Mandante = (feitos dele em casa + sofridos do visitante fora)
  / 2; visitante = (feitos dele fora + sofridos do mandante em casa) / 2; total = soma. Com 2 ou mais confrontos diretos
  (os 4 últimos, qualquer mando), 80% da projeção + 20% da média deles. Pelo menos 6 jogos de cada lado.
- **Chance:** Poisson nos gols; nos outros, binomial negativa com a dispersão da projeção do modelo do jogo (sem ela,
  Poisson). Sem calibração e sem encolher para a casa: é o método como o usuário pediu.
- **Entrada:** na foto antecipada (a mesma do Diário), até 70 min antes do apito, na casa de referência (Pinnacle
  primeiro), linhas ,5. O lado em que o método passa a casa sem margem em 5+ pontos, odd 1,40–5,00; o de maior
  diferença; uma por mercado por jogo; 1 unidade; fora da banca e do Agente de Risco.
- **Critério:** com 100 entradas liquidadas, lucro médio > 0 (teste t unilateral, p < 0,05) e acerto acima da chance
  da casa sem margem; prazo 31/05/2027. Resultado de cada entrada à mostra (o Diário não é lacrado).

**Versão 2 (16/12/2026):** o v1 fechou as 100 entradas sem aprovação (57 acertos contra 49,8; p = 0,19). O v2 repete a
mesma regra em 400 entradas novas, com uma avaliação só, no fim, e o p calculado por jogo: entradas do mesmo jogo não
são independentes.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np
from scipy import stats as scipy_stats
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from intellisports.forecasting import counts
from intellisports.models import (
    LineProjection,
    Match,
    PreliveJournalEntry,
    PrematchOdds,
    ProtocolRegistration,
    as_utc,
)
from intellisports.services import lines, odds_math, prelive_journal

KEY = "user_method_l10_v1"
METHOD = "user_l10"
GAMES = 10
MIN_GAMES = 6
H2H_GAMES = 4
H2H_MIN = 2
H2H_WEIGHT = 0.2
EDGE = 0.05
ODDS = (1.40, 5.00)
TARGET = 100
DEADLINE = "2027-05-31"
COUNT = {"goals_ou": lines.GOALS_BASE, **{k: lines.MARKETS[k] for k in ("corners", "cards", "shots_on")}}
NAMES = {"goals_ou": "gols", "corners": "escanteios", "cards": "cartões", "shots_on": "chutes no gol"}

PROTOCOL: dict[str, Any] = {
    "key": KEY,
    "version": 1,
    "counts_in_n": True,
    "name": "Método do usuário: histórico jogo a jogo (últimos 10 jogos)",
    "hypothesis": (
        "A projeção pelos últimos 10 jogos (mandante em casa, visitante fora, a favor e contra, confronto direto) acha "
        "jogos em que a casa erra: onde discorda da Pinnacle sem margem em 5+ pontos, o lado do método ganha mais do "
        "que a casa prevê e dá lucro."
    ),
    "rule": (
        "Gols, escanteios, cartões (amarelo 1, vermelho 2) e chutes no gol, total do jogo. Projeção: (feitos do "
        "mandante em casa + sofridos do visitante fora)/2 + (feitos do visitante fora + sofridos do mandante em "
        "casa)/2, últimos 10 de cada (mínimo 6); 2+ confrontos diretos (4 últimos): 80% projeção + 20% média deles. "
        "Chance: Poisson (gols) ou binomial negativa com a dispersão do modelo do jogo. Foto antecipada até 70 min "
        "antes, casa de referência (Pinnacle primeiro), linhas ,5; lado com +5 pts sobre a casa sem margem e odd "
        "1,40–5,00, o de maior diferença; um por mercado por jogo; jogos com apito depois do registro."
    ),
    "stake": "1 unidade fixa por entrada, fora da banca e do Agente de Risco.",
    "criterion": (
        f"Com {TARGET} entradas liquidadas: lucro médio > 0 com teste t unilateral p < 0,05 e acerto acima da chance "
        "da casa sem margem."
    ),
    "stop_rule": f"{TARGET} entradas liquidadas; sem isso até {DEADLINE}, inconclusivo.",
    "visibility": "Resultado de cada entrada à mostra no Diário (descritivo).",
    "deadline": DEADLINE,
}
EXPLORATION_KEY = "explore_user_l10_hist_v1"
EXPLORATION: dict[str, Any] = {
    "key": EXPLORATION_KEY,
    "version": 1,
    "counts_in_n": True,
    "name": "Exploração: projeção pelos últimos 5 a 10 jogos contra a casa",
    "hypothesis": "Médias recentes por mando, confronto direto e situação na tabela acrescentam à chance da casa.",
    "rule": (
        "~24 variações (L5, L10, L10 aditiva, +confronto, +liga, +árbitro, recorte sem objetivo) em gols (5.323 jogos, "
        "2019/20–2022/23, Pinnacle), chutes (6.776 jogos), escanteios e cartões (165 jogos desde 28/11/2026, "
        "Pinnacle); temporadas reservadas intocadas."
    ),
    "criterion": "Descritivo: log loss contra a casa e acerto nos desacordos de 5+ pts.",
    "deadline": "2026-12-12",
}
EXPLORATION_RESULT = {
    "verdict": "rejected",
    "summary": (
        "Nenhuma versão bateu a casa. Gols: nos desacordos a projeção dizia 66–71% e saíram 50% (como a Pinnacle), "
        "lucro −3,5% a −6,4%, CLV −2,5% a −3,2%. Escanteios e cartões: log loss pior que a Pinnacle em todas as "
        "versões; só o árbitro empata nos cartões. Chutes: L5/L10 pior que a média da liga."
    ),
}


KEY_V2 = "user_method_l10_v2"
TARGET_V2 = 400
ALPHA = 0.05
DEADLINE_V2 = datetime(2027, 5, 31, 23, 59, tzinfo=UTC)
PROTOCOL_V2: dict[str, Any] = {
    "key": KEY_V2,
    "version": 2,
    "counts_in_n": True,
    "name": "Método do usuário: histórico jogo a jogo (últimos 10 jogos), 400 entradas",
    "hypothesis": PROTOCOL["hypothesis"],
    "rule": PROTOCOL["rule"],
    "sample": (
        "Só entradas decididas depois deste registro, nas 45 competições acompanhadas em 16/12/2026. As 100 do v1 e as "
        "entradas já decididas antes do registro ficam de fora. Contam as 400 primeiras liquidadas (ordem de "
        "liquidação, apito e número da entrada); devolvidas não contam."
    ),
    "stake": PROTOCOL["stake"],
    "criterion": (
        f"Com {TARGET_V2} entradas liquidadas: lucro médio > 0 com p unilateral < 0,05, calculado por jogo (erro "
        "agrupado: entradas do mesmo jogo não são independentes), e acerto acima da chance da casa sem margem."
    ),
    "stop_rule": (
        f"Uma avaliação só, com {TARGET_V2} entradas liquidadas; sem isso até 31/05/2027, inconclusivo. Olhar o saldo "
        "parcial não muda a regra, o tamanho nem o critério."
    ),
    "visibility": "Resultado de cada entrada à mostra no Diário (descritivo).",
    "note": "Repetição do v1, que não foi aprovado (57 acertos em 100, contra 49,8 previstos; p = 0,19).",
    "deadline": DEADLINE,
}


def registered_at(db: Session) -> datetime | None:
    row = db.scalar(select(ProtocolRegistration).where(ProtocolRegistration.key == KEY))
    return as_utc(row.registered_at) if row is not None else None


def register(db: Session, user_id: Any, now: datetime) -> bool:
    """Registra o método e a exploração dos analistas (cada um soma 1 no N). False se já registrados."""
    from intellisports.services.observation import protocol_hash  # tardia: a observação importa muitos serviços

    if registered_at(db) is not None:
        return False
    db.add(
        ProtocolRegistration(
            user_id=user_id,
            key=EXPLORATION_KEY,
            registered_at=now,
            protocol=EXPLORATION,
            protocol_hash=protocol_hash(EXPLORATION),
            result={"final": EXPLORATION_RESULT},
            finished_at=now,
        )  # fmt: skip
    )
    db.add(
        ProtocolRegistration(
            user_id=user_id,
            key=KEY,
            registered_at=now,
            protocol=PROTOCOL,
            protocol_hash=protocol_hash(PROTOCOL),
            result={},
        )  # fmt: skip
    )
    db.commit()
    return True


def _registration_v2(db: Session, user_id: uuid.UUID | None = None) -> ProtocolRegistration | None:
    query = select(ProtocolRegistration).where(ProtocolRegistration.key == KEY_V2)
    if user_id is not None:
        query = query.where(ProtocolRegistration.user_id == user_id)
    return db.scalar(query)


def register_v2(db: Session, user_id: uuid.UUID, now: datetime) -> bool:
    """Registra o v2 (soma 1 no N). False se já registrado."""
    from intellisports.services.observation import protocol_hash  # tardia: a observação importa muitos serviços

    if _registration_v2(db) is not None:
        return False
    db.add(
        ProtocolRegistration(
            user_id=user_id,
            key=KEY_V2,
            registered_at=now,
            protocol=PROTOCOL_V2,
            protocol_hash=protocol_hash(PROTOCOL_V2),
            result={},
        )  # fmt: skip
    )
    db.commit()
    return True


def _entries_v2(db: Session, reg: ProtocolRegistration) -> list[PreliveJournalEntry]:
    """As entradas do v2, na ordem de liquidação (abertas e devolvidas no fim ou fora, conforme quem chama)."""
    start = as_utc(reg.registered_at)
    rows = db.scalars(
        select(PreliveJournalEntry)
        .where(
            PreliveJournalEntry.method == METHOD,
            PreliveJournalEntry.decided_at > start,
            PreliveJournalEntry.kickoff > start,
        )
        .order_by(PreliveJournalEntry.settled_at, PreliveJournalEntry.kickoff, PreliveJournalEntry.id)
    )
    return list(rows)


def _settled(rows: list[PreliveJournalEntry]) -> list[PreliveJournalEntry]:
    return [r for r in rows if r.settled_at is not None and not r.void and r.profit is not None]


def clustered_p(profits: np.ndarray, games: np.ndarray) -> float | None:
    """p unilateral para lucro médio > 0 com o erro agrupado por jogo (t com jogos − 1 graus de liberdade)."""
    labels = np.unique(games)
    n, g = len(profits), len(labels)
    if g < 3:
        return None
    mean = float(profits.mean())
    sums = np.array([float((profits[games == k] - mean).sum()) for k in labels])
    error = float(np.sqrt((sums**2).sum() * g / (g - 1))) / n
    return float(scipy_stats.t.sf(mean / error, g - 1)) if error > 0 else None


def evaluate_v2(rows: list[PreliveJournalEntry], complete: bool) -> dict[str, Any]:
    profits = np.array([r.profit for r in rows], dtype=float)
    p_value = clustered_p(profits, np.array([r.match_id for r in rows])) if rows else None
    wins, expected = int((profits > 0).sum()), float(sum(r.market_prob for r in rows))
    verdict = "inconclusive"
    if complete:
        good = p_value is not None and p_value < ALPHA and profits.mean() > 0 and wins > expected
        verdict = "approved" if good else "rejected"
    return {
        "entries": len(rows),
        "games": len({r.match_id for r in rows}),
        "wins": wins,
        "expected_wins": round(expected, 1),
        "profit": round(float(profits.sum()), 2),
        "mean_profit": round(float(profits.mean()), 4) if rows else None,
        "p_value": round(p_value, 4) if p_value is not None else None,
        "verdict": verdict,
    }


def run_v2(db: Session, now: datetime) -> str:
    """Avalia uma vez só, com 400 entradas liquidadas (ou no prazo), e congela o resultado."""
    reg = _registration_v2(db)
    if reg is None:
        return "v2 não registrado"
    if reg.finished_at is not None:
        return "v2 encerrado"
    done = _settled(_entries_v2(db, reg))
    complete = len(done) >= TARGET_V2
    if complete or now > DEADLINE_V2:
        final = evaluate_v2(done[:TARGET_V2], complete)
        reg.result, reg.finished_at = {**(reg.result or {}), "final": final}, now
        db.commit()
        return f"v2 avaliado: {final['verdict']}"
    return f"v2 com {len(done)} de {TARGET_V2}"


def stop_v2(db: Session, now: datetime, reason: str) -> dict[str, Any] | None:
    """Interrompe o v2 por decisão do usuário: congela o parcial como inconclusivo (sem as 400, não há veredito) e
    anota o desvio. Daqui para frente o método não gera entradas. None se não registrado ou já encerrado."""
    reg = _registration_v2(db)
    if reg is None or reg.finished_at is not None:
        return None
    done = _settled(_entries_v2(db, reg))
    final = {**evaluate_v2(done[:TARGET_V2], complete=False), "stopped_by_user": reason}
    deviations = [*(reg.result or {}).get("deviations", []), {"at": now.isoformat(), "note": reason}]
    reg.result, reg.finished_at = {**(reg.result or {}), "final": final, "deviations": deviations}, now
    db.commit()
    return final


def section_v2(db: Session, user_id: uuid.UUID) -> dict[str, Any]:
    reg = _registration_v2(db, user_id)
    if reg is None:
        return {"registered": False, "protocol": PROTOCOL_V2}
    rows = _entries_v2(db, reg)
    out: dict[str, Any] = {
        "registered": True,
        "registered_at": as_utc(reg.registered_at).isoformat(),
        "protocol": reg.protocol,
        "protocol_hash": reg.protocol_hash,
        "games": len({r.match_id for r in rows}),
        "collected": min(len(_settled(rows)), TARGET_V2),
        "pending": sum(1 for r in rows if r.settled_at is None and not r.void),
        "target": TARGET_V2,
        "ready": reg.finished_at is not None,
    }
    if reg.finished_at is not None:
        out["final"] = (reg.result or {}).get("final")
    return out


def _venue(db: Session, team_id: int, home: bool, before: datetime, market: lines.Market) -> list[tuple[int, int]]:
    """(feitos, sofridos) nos últimos 10 jogos do time neste mando, antes do apito."""
    side = Match.home_team_id if home else Match.away_team_id
    query = (
        select(Match)
        .where(side == team_id, Match.status == "finished", Match.kickoff_utc < before)
        .order_by(Match.kickoff_utc.desc())
        .limit(GAMES * 3)
    )
    out = []
    for m in db.scalars(query):
        n = market.count(m)
        if n is None:
            continue
        out.append((n[0], n[1]) if home else (n[1], n[0]))
        if len(out) >= GAMES:
            break
    return out


def _h2h(db: Session, match: Match, market: lines.Market) -> list[int]:
    pair = or_(
        (Match.home_team_id == match.home_team_id) & (Match.away_team_id == match.away_team_id),
        (Match.home_team_id == match.away_team_id) & (Match.away_team_id == match.home_team_id),
    )
    query = (
        select(Match)
        .where(pair, Match.status == "finished", Match.kickoff_utc < match.kickoff_utc)
        .order_by(Match.kickoff_utc.desc())
        .limit(H2H_GAMES * 2)
    )
    out = []
    for m in db.scalars(query):
        n = market.count(m)
        if n is not None:
            out.append(n[0] + n[1])
    return out[:H2H_GAMES]


def projection(db: Session, match: Match, key: str) -> dict[str, Any] | None:
    """Total esperado pelo método (e as partes), ou None com menos de 6 jogos num dos lados."""
    market = COUNT[key]
    before = as_utc(match.kickoff_utc)
    home = _venue(db, match.home_team_id, True, before, market)
    away = _venue(db, match.away_team_id, False, before, market)
    if len(home) < MIN_GAMES or len(away) < MIN_GAMES:
        return None

    def mean(xs: list[int]) -> float:
        return sum(xs) / len(xs)

    home_for, home_against = mean([f for f, _ in home]), mean([a for _, a in home])
    away_for, away_against = mean([f for f, _ in away]), mean([a for _, a in away])
    lam = (home_for + away_against) / 2 + (away_for + home_against) / 2
    h2h = _h2h(db, match, market)
    if len(h2h) >= H2H_MIN:
        lam = (1 - H2H_WEIGHT) * lam + H2H_WEIGHT * mean(h2h)
    return {"lam": lam, "home_games": len(home), "away_games": len(away), "h2h_games": len(h2h)}


def _alpha(db: Session, match_id: int, key: str) -> float:
    if key == "goals_ou":
        return 0.0
    proj = db.get(LineProjection, (match_id, key))
    return float(proj.alpha) if proj is not None and proj.alpha else 0.0


def pick(db: Session, match: Match, key: str, row: PrematchOdds | None) -> tuple[str, dict[str, Any]] | None:
    """(casa, entrada) do método neste mercado, ou None (sem histórico, sem preço ou sem diferença de 5+ pts)."""
    books = ((row.prices or {}).get(prelive_journal.BOOK_KEYS[key]) or {}) if row is not None else {}
    book = lines._reference_book(books) if books else None
    proj = projection(db, match, key)
    if book is None or proj is None:
        return None
    alpha = _alpha(db, match.id, key)
    best: dict[str, Any] | None = None
    for line_key, quote in (books.get(book) or {}).items():
        line = float(line_key)
        if line % 1 != 0.5 or not quote.get("over") or not quote.get("under"):
            continue
        over = counts.negbin_over(proj["lam"], alpha, line)
        fair = odds_math.fair_probabilities([quote["over"], quote["under"]])
        for side, model, prob in (("over", over, fair[0]), ("under", 1 - over, fair[1])):
            odd = float(quote[side])
            edge = model - prob
            if edge < EDGE or not ODDS[0] <= odd <= ODDS[1]:
                continue
            if best is None or edge > best["edge"]:
                label = f"{'Mais' if side == 'over' else 'Menos'} de {f'{line:g}'.replace('.', ',')} {NAMES[key]}"
                best = {"line": line, "side": side, "odd": odd, "model": model, "market_prob": prob, "edge": edge,
                        "selection_label": label, "lam": proj["lam"]}  # fmt: skip
    return (book, best) if best is not None else None


def freeze(db: Session, now: datetime) -> int:
    """Congela as entradas do método nos jogos que começam em até 70 min (cada mercado de cada jogo uma vez)."""
    start = registered_at(db)
    if start is None:
        return 0
    second = _registration_v2(db)
    if second is not None and second.finished_at is not None:
        return 0  # v2 encerrado (no tamanho ou interrompido pelo usuário): o método não gera mais entradas
    soon = db.scalars(
        select(Match).where(
            Match.status == "scheduled",
            Match.kickoff_utc > max(now, start),
            Match.kickoff_utc <= now + prelive_journal.FREEZE_BEFORE,
        )
    ).all()
    added = 0
    for match in soon:
        row = db.get(PrematchOdds, (match.id, prelive_journal.DECISION_SOURCE))
        if row is None:
            continue
        done = set(
            db.scalars(
                select(PreliveJournalEntry.market).where(
                    PreliveJournalEntry.match_id == match.id, PreliveJournalEntry.method == METHOD
                )
            )
        )
        for key in COUNT:
            if key in done:
                continue
            found = pick(db, match, key, row)
            if found is None:
                continue
            book, p = found
            db.add(
                PreliveJournalEntry(
                    match_id=match.id,
                    market=key,
                    method=METHOD,
                    line=p["line"],
                    side=p["side"],
                    selection_label=p["selection_label"][:80],
                    odd=p["odd"],
                    book=book,
                    model=round(p["model"], 4),
                    market_prob=round(p["market_prob"], 4),
                    edge=round(p["edge"], 4),
                    kickoff=as_utc(match.kickoff_utc),
                    decided_at=now,
                    price_at=as_utc(row.captured_at),
                )  # fmt: skip
            )
            added += 1
    if added:
        db.commit()
    return added


def preview(db: Session, now: datetime, horizon: timedelta = timedelta(hours=24)) -> list[dict[str, Any]]:
    """O que o método escolheria agora nos jogos das próximas horas (sem gravar)."""
    games = db.scalars(
        select(Match).where(Match.status == "scheduled", Match.kickoff_utc > now, Match.kickoff_utc <= now + horizon)
    ).all()
    out = []
    for match in games:
        row = db.get(PrematchOdds, (match.id, prelive_journal.DECISION_SOURCE))
        for key in COUNT:
            found = pick(db, match, key, row)
            if found:
                out.append({"match_id": match.id, "kickoff": as_utc(match.kickoff_utc), "market": key,
                            "book": found[0], **found[1]})  # fmt: skip
    return sorted(out, key=lambda p: p["kickoff"])
