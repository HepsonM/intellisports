"""Escanteio nos 10 primeiros minutos (mercado pré-jogo "Corners. total between 0 and 10m", mais/menos 0,5).

Descrição, não sinal (regras 6 e 7): para cada jogo coletado com a odd desse mercado, mostra
- a chance de "sai escanteio até os 10 minutos" pela casa, sem a margem (hoje praticamente só a Bet365 cota);
- uma estimativa independente pela linha de escanteios do jogo da Pinnacle (casa afiada): o total esperado de
  escanteios λ sai da linha principal sem margem (Poisson), e a chance de pelo menos um nos 10 primeiros minutos é
  1 − e^(−λ·10/90) (ritmo uniforme; o começo de jogo costuma ter ritmo menor, e os dados vão dizer);
- o que aconteceu, pelas fotos minuto a minuto: sim, não ou indefinido (escanteio na virada do minuto 10, entre
  duas fotos, sem como saber de que lado caiu).

Virar regra de aposta é uma hipótese nova: pré-registro e N, como qualquer outra.
"""

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.models import LiveSnapshot, Match, PrematchOdds, Team, as_utc
from intellisports.services import live

WINDOW = 10  # minutos
SOURCE = live.API_FOOTBALL_SOURCE


def _poisson_over(lam: float, line: float) -> float:
    """P(X > line) para Poisson(λ); linha inteira devolve a chance condicionada a não empatar (devolução)."""
    k = math.floor(line)
    cdf = sum(math.exp(-lam) * lam**i / math.factorial(i) for i in range(k + 1))
    if line == k:  # linha inteira: X == line devolve a aposta
        p_eq = math.exp(-lam) * lam**k / math.factorial(k)
        over = 1 - cdf
        under = cdf - p_eq
        return over / (over + under) if over + under > 0 else 0.5
    return 1 - cdf


def lambda_from_lines(lines: dict[str, dict[str, float]]) -> float | None:
    """Total esperado de escanteios pela linha mais equilibrada (odds mais próximas), sem margem, por bissecção."""
    best: tuple[float, float, float] | None = None
    for line_text, prices in lines.items():
        over, under = prices.get("over"), prices.get("under")
        if not over or not under or over <= 1 or under <= 1:
            continue
        gap = abs(over - under)
        if best is None or gap < best[0]:
            p_over = (1 / over) / (1 / over + 1 / under)
            best = (gap, float(line_text), p_over)
    if best is None:
        return None
    _, line, target = best
    lo, hi = 0.5, 30.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if _poisson_over(mid, line) < target:
            lo = mid
        else:
            hi = mid
    return round((lo + hi) / 2, 2)


def p_early(lam: float, minutes: int = WINDOW) -> float:
    return 1 - math.exp(-lam * minutes / 90)


def _corners(snap: LiveSnapshot) -> int | None:
    """Escanteios na foto. A fonte omite o campo enquanto está zerado: com as outras estatísticas presentes, é 0."""
    stats = snap.stats or {}
    home, away = stats.get("home") or {}, stats.get("away") or {}
    if not home and not away:
        return None
    return int(home.get("corners") or 0) + int(away.get("corners") or 0)


def outcome(snapshots: list[LiveSnapshot]) -> bool | None:
    """Saiu escanteio até os 10 minutos? None quando não dá para saber (sem fotos do começo ou escanteio na virada)."""
    ordered = [s for s in sorted(snapshots, key=lambda s: (s.captured_at, s.minute)) if s.status in ("1H", "HT", "2H")]
    before = [s for s in ordered if s.minute <= WINDOW and _corners(s) is not None]
    after = [s for s in ordered if s.minute > WINDOW and _corners(s) is not None]
    if before and (_corners(before[-1]) or 0) > 0:
        return True
    if not before or before[0].minute > 3:  # sem fotos do começo do jogo: não dá para afirmar "nenhum"
        return None
    if not after:
        return None
    first_after = after[0]
    if (_corners(first_after) or 0) == 0:
        return False
    # Saiu escanteio entre a última foto até o minuto 10 e a primeira depois: só é "não" se a foto do minuto 10 existe
    # e a seguinte é do minuto 11 — ainda assim o lance pode ser do minuto 10. Fica indefinido.
    return None


@dataclass(frozen=True)
class EarlyRow:
    match_id: int
    league: str
    kickoff_utc: datetime
    home: str
    away: str
    odd_over: float
    odd_under: float
    books: int
    fair_over: float
    lam: float | None
    model_over: float | None
    happened: bool | None
    finished: bool


def rows(db: Session, limit: int = 200) -> list[EarlyRow]:
    out = []
    odds = db.scalars(
        select(PrematchOdds).where(PrematchOdds.source == SOURCE).order_by(PrematchOdds.captured_at.desc()).limit(2000)
    )
    for row in odds:
        prices: dict[str, Any] = row.prices or {}
        c10 = (prices.get("market_avg") or {}).get("c10")
        if not c10 or not c10.get("over") or not c10.get("under"):
            continue
        match = db.get(Match, row.match_id)
        if match is None:
            continue
        over, under = float(c10["over"]), float(c10["under"])
        fair = (1 / over) / (1 / over + 1 / under)
        lam = lambda_from_lines((prices.get("pinnacle") or {}).get("corners_lines") or {})
        snaps = list(
            db.scalars(select(LiveSnapshot).where(LiveSnapshot.match_id == match.id, LiveSnapshot.source == SOURCE))
        )
        out.append(
            EarlyRow(
                match_id=match.id,
                league=match.league,
                kickoff_utc=as_utc(match.kickoff_utc),
                home=(db.get(Team, match.home_team_id) or Team(name="?")).name,
                away=(db.get(Team, match.away_team_id) or Team(name="?")).name,
                odd_over=over,
                odd_under=under,
                books=int(prices.get("c10_books") or 1),
                fair_over=round(fair, 3),
                lam=lam,
                model_over=round(p_early(lam), 3) if lam else None,
                happened=outcome(snaps) if snaps else None,
                finished=match.status == "finished",
            )
        )
        if len(out) >= limit:
            break
    return sorted(out, key=lambda r: r.kickoff_utc, reverse=True)


def summary(items: list[EarlyRow]) -> dict[str, Any]:
    """Descrição dos jogos encerrados com resultado conhecido: frequência real contra a média das chances."""
    done = [r for r in items if r.finished and r.happened is not None]
    n = len(done)
    if not n:
        return {"games": 0, "undetermined": sum(1 for r in items if r.finished and r.happened is None)}
    hits = sum(1 for r in done if r.happened)
    modeled = [r.model_over for r in done if r.model_over is not None]
    return {
        "games": n,
        "undetermined": sum(1 for r in items if r.finished and r.happened is None),
        "rate": round(hits / n, 3),
        "fair_avg": round(sum(r.fair_over for r in done) / n, 3),
        "model_avg": round(sum(modeled) / len(modeled), 3) if modeled else None,
        # Lucro médio por unidade de apostar sempre no "mais" ou sempre no "menos", à odd da casa (só descrição).
        "roi_over": round(sum((r.odd_over - 1) if r.happened else -1 for r in done) / n, 3),
        "roi_under": round(sum(-1 if r.happened else (r.odd_under - 1) for r in done) / n, 3),
    }
