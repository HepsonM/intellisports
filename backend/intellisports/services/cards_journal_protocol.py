"""Pré-registro: o Diário de cartões acerta mais do que a casa previa? (preparado em 21/12/2026, pedido do usuário)

O medidor de consistência de Resultados (21/12/2026) mostrou o Diário de cartões acima da casa: 81 acertos em 144
decididas (56%) contra 47% previstos pela casa sem margem, faixa de +1 a +17 pts. Com ~18 estratégias medidas, uma
passar por acaso é esperado. Por isso esta repetição só com entradas novas, decididas depois do registro.

Regra congelada no registro (hash):
- **as entradas da família cartões do Diário pré-live do sistema** (cartões do mandante, do visitante e handicap de
  cartões), uma por jogo, decididas na foto antecipada até 70 min antes, como o Diário decide hoje (lado com +5 pts
  sobre a casa sem margem, odd 1,40–5,00, Pinnacle primeiro);
- **calibração congelada:** os coeficientes (c, b) de cada mercado de cartões no momento do registro ficam no
  protocolo e valem até o fim do estudo; a calibração contínua segue para os outros mercados. A revisão semanal
  (corte e ajustes) não mexe nos cartões enquanto o estudo estiver aberto;
- **régua principal: acerto contra a casa.** Nas 300 primeiras entradas decididas (devolvidas ficam fora; meia vitória
  conta como acerto e meia derrota como erro, como no medidor), acertos − soma das chances da casa sem margem > 0, com
  p unilateral < 0,05 (z pela variância das chances da casa). Junto: lucro médio > 0. Os dois precisam passar;
- CLV a ~5 min e a 1 h só descritivos (a odd de cartões quase não anda até o apito);
- uma avaliação só; sem 300 até 31/05/2027, inconclusivo. Resultado de cada entrada à mostra no Diário.
"""

import math
import uuid
from datetime import UTC, datetime
from typing import Any

from scipy import stats as scipy_stats
from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.domain import markets
from intellisports.models import PreliveJournalEntry, ProtocolRegistration, as_utc
from intellisports.services import calibration

KEY = "journal_cards_v1"
FAMILY = "cartoes"
CARD_MARKETS = ("home_cards", "away_cards", "cards_ah")
TARGET = 300
ALPHA = 0.05
DEADLINE = datetime(2027, 5, 31, 23, 59, tzinfo=UTC)

BASE_PROTOCOL: dict[str, Any] = {
    "key": KEY,
    "version": 1,
    "counts_in_n": True,
    "name": "Diário de cartões: acerto contra a casa em 300 entradas novas",
    "hypothesis": (
        "O candidato de valor dos cartões do Diário pré-live (cartões do mandante, do visitante e handicap de cartões) "
        "acerta mais do que a chance da casa sem margem previa. Leitura que motivou (medidor de 21/12/2026, todo o "
        "histórico, visto antes do registro): 81 acertos em 144 decididas (56%) contra 47% previstos."
    ),
    "rule": (
        "As entradas da família cartões do Diário do sistema, como ele decide hoje: foto antecipada até 70 min antes "
        "do apito; lado com +5 pts sobre a casa sem margem e odd 1,40–5,00 (Pinnacle primeiro); uma por jogo (a de "
        "maior diferença); 1 unidade. Calibração dos cartões congelada nos coeficientes deste registro; revisão "
        "semanal sem corte nem ajuste nos cartões enquanto o estudo estiver aberto."
    ),
    "sample": (
        "Só entradas decididas depois deste registro, de jogos com apito depois dele, nas competições que o Diário "
        "acompanha. Contam as 300 primeiras decididas (ordem de liquidação, apito e número da entrada); devolvidas "
        "ficam fora."
    ),
    "criterion": (
        f"Com {TARGET} decididas: acertos acima da soma das chances da casa sem margem, com p unilateral < "
        "0,05 (z pela variância das chances da casa), e lucro médio > 0. CLV só descritivo."
    ),
    "stop_rule": (
        f"Uma avaliação só, com {TARGET} decididas; sem isso até 31/05/2027, inconclusivo. Olhar o "
        "saldo parcial não muda a regra, o tamanho nem o critério."
    ),
    "visibility": "Resultado de cada entrada à mostra no Diário (descritivo).",
    "deadline": DEADLINE.date().isoformat(),
}


def frozen_coefficients(db: Session) -> dict[str, list[float]]:
    """(c, b) em vigor agora para cada mercado de cartões (o que o Diário usaria neste momento)."""
    table = calibration.corrections(db)
    return {k: [round(v, 6) for v in calibration.correction_for(k, table)] for k in CARD_MARKETS}


def build_protocol(db: Session) -> dict[str, Any]:
    return {**BASE_PROTOCOL, "calibration": frozen_coefficients(db)}


def registration(db: Session, user_id: uuid.UUID | None = None) -> ProtocolRegistration | None:
    query = select(ProtocolRegistration).where(ProtocolRegistration.key == KEY)
    if user_id is not None:
        query = query.where(ProtocolRegistration.user_id == user_id)
    return db.scalar(query)


def register(db: Session, user_id: uuid.UUID, now: datetime) -> bool:
    """Registra o estudo (soma 1 no N), congelando a calibração dos cartões. False se já registrado."""
    from intellisports.services.observation import protocol_hash  # tardia: a observação importa muitos serviços

    if registration(db) is not None:
        return False
    protocol = build_protocol(db)
    db.add(
        ProtocolRegistration(
            user_id=user_id,
            key=KEY,
            registered_at=now,
            protocol=protocol,
            protocol_hash=protocol_hash(protocol),
            result={},
        )  # fmt: skip
    )
    db.commit()
    return True


def open_study(db: Session) -> ProtocolRegistration | None:
    reg = registration(db)
    return reg if reg is not None and reg.finished_at is None else None


def frozen_table(db: Session) -> dict[str, calibration.Correction] | None:
    """Os coeficientes congelados dos cartões enquanto o estudo estiver aberto; None sem estudo aberto."""
    reg = open_study(db)
    if reg is None:
        return None
    frozen = (reg.protocol or {}).get("calibration") or {}
    return {k: (float(v[0]), float(v[1])) for k, v in frozen.items()}


def is_card_market(key: str) -> bool:
    return markets.family_of(key) == FAMILY


def _entries(db: Session, reg: ProtocolRegistration) -> list[PreliveJournalEntry]:
    start = as_utc(reg.registered_at)
    rows = db.scalars(
        select(PreliveJournalEntry)
        .where(
            PreliveJournalEntry.method == "system",
            PreliveJournalEntry.market.in_(CARD_MARKETS),
            PreliveJournalEntry.decided_at > start,
            PreliveJournalEntry.kickoff > start,
        )
        .order_by(PreliveJournalEntry.settled_at, PreliveJournalEntry.kickoff, PreliveJournalEntry.id)
    )
    return list(rows)


def _decided(rows: list[PreliveJournalEntry]) -> list[PreliveJournalEntry]:
    """Liquidadas, não anuladas e não devolvidas (lucro diferente de zero)."""
    return [r for r in rows if r.settled_at is not None and not r.void and abs(r.profit or 0.0) > 1e-9]


def evaluate(rows: list[PreliveJournalEntry], complete: bool) -> dict[str, Any]:
    n = len(rows)
    wins = sum(1 for r in rows if (r.profit or 0.0) > 0)
    expected = sum(float(r.market_prob) for r in rows)
    var = sum(float(r.market_prob) * (1 - float(r.market_prob)) for r in rows)
    z = (wins - expected) / math.sqrt(var) if var > 0 else None
    p_value = float(scipy_stats.norm.sf(z)) if z is not None else None
    profit = sum(float(r.profit or 0.0) for r in rows)
    clv5 = [float(r.clv5) for r in rows if r.clv5 is not None]
    clv1 = [float(r.clv) for r in rows if r.clv is not None]
    verdict = "inconclusive"
    if complete:
        good = p_value is not None and p_value < ALPHA and wins > expected and profit > 0
        verdict = "approved" if good else "rejected"
    return {
        "entries": n,
        "games": len({r.match_id for r in rows}),
        "wins": wins,
        "expected_wins": round(expected, 1),
        "hit_rate": round(wins / n, 3) if n else None,
        "implied": round(expected / n, 3) if n else None,
        "z": round(z, 3) if z is not None else None,
        "p_value": round(p_value, 4) if p_value is not None else None,
        "profit": round(profit, 2),
        "mean_profit": round(profit / n, 4) if n else None,
        "clv5": round(sum(clv5) / len(clv5), 4) if clv5 else None,
        "clv1": round(sum(clv1) / len(clv1), 4) if clv1 else None,
        "verdict": verdict,
    }


def run(db: Session, now: datetime) -> str:
    """Avalia uma vez só, com 300 decididas (ou no prazo), e congela o resultado."""
    reg = registration(db)
    if reg is None:
        return "não registrado"
    if reg.finished_at is not None:
        return "encerrado"
    done = _decided(_entries(db, reg))
    complete = len(done) >= TARGET
    if complete or now > DEADLINE:
        final = evaluate(done[:TARGET], complete)
        reg.result, reg.finished_at = {**(reg.result or {}), "final": final}, now
        db.commit()
        return f"avaliado: {final['verdict']}"
    return f"{len(done)} de {TARGET}"


def section(db: Session, user_id: uuid.UUID) -> dict[str, Any]:
    reg = registration(db, user_id)
    if reg is None:
        return {"registered": False, "protocol": BASE_PROTOCOL}
    rows = _entries(db, reg)
    out: dict[str, Any] = {
        "registered": True,
        "registered_at": as_utc(reg.registered_at).isoformat(),
        "protocol": reg.protocol,
        "protocol_hash": reg.protocol_hash,
        "games": len({r.match_id for r in rows}),
        "collected": min(len(_decided(rows)), TARGET),
        "pending": sum(1 for r in rows if r.settled_at is None and not r.void),
        "target": TARGET,
        "ready": reg.finished_at is not None,
    }
    if reg.finished_at is not None:
        out["final"] = (reg.result or {}).get("final")
    return out
