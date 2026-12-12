"""Mercados que saem da matriz "mandante i × visitante j" dos modelos por time: handicap asiático, 1x2, dupla chance,
ambos marcam e mais/menos de gols (escanteios, cartões e gols).

A matriz vem das projeções por time (`LineProjection` de `home_*` e `away_*`) e do fator de dependência σ de cada base,
escolhido fora da amostra de avaliação (`scripts/evaluate_corners_handicap.py`). Cada lado de cada linha com preço
vira uma escolha no mesmo formato de `lines.picks`: chance do modelo × chance da casa sem margem, odd justa, diferença
e se passa nas regras de valor (+5 pts e odd 1,40–5,00).

Estudo: nada aqui é sinal de aposta.
"""

from dataclasses import dataclass
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.evaluation import settlement
from intellisports.forecasting import grid_markets
from intellisports.models import LineProjection, LiveSnapshot, Match, PrematchOdds, as_utc
from intellisports.services import alerts, lines, odds_math

# Dependência entre as contagens dos dois times. Escanteios: σ escolhido em 2019–2021 e avaliado em 2022–2026
# (correlação dos resíduos −0,19). Gols: σ = 0 (o σ negativo estragava os totais, `scripts/diagnose_totals.py`).
# Cartões: fator comum (árbitro, jogo quente) de σ −0,2 ≈ √ln(1 + α), que tira do α de cada lado a parte comum e mantém
# a variância de cada um; em 2022–2026 deixa os totais mais certos nas pontas (mais de 7,5: 11,9% × 12,3% real) e o
# handicap um pouco melhor, ainda com o mandante superestimado (fica em calibração).
SIGMA = {"corners": 0.15, "cards": -0.2, "goals": 0.0}
GRID_SIZE = {"corners": 31, "cards": 16, "goals": 11}


@dataclass(frozen=True)
class GridMarket:
    key: str
    name: str
    base: str  # corners | cards | goals
    kind: str  # ah | 1x2 | dc | btts | ou
    book_key: str


GRID_MARKETS: dict[str, GridMarket] = {
    m.key: m
    for m in (
        GridMarket("goals_1x2", "Resultado", "goals", "1x2", "goals_1x2_books"),
        GridMarket("goals_dc", "Dupla chance", "goals", "dc", "goals_dc_books"),
        GridMarket("goals_ou", "Gols no jogo", "goals", "ou", "goals_ou_books"),
        GridMarket("goals_ah", "Handicap asiático", "goals", "ah", "goals_ah_books"),
        GridMarket("btts", "Ambos marcam", "goals", "btts", "btts_books"),
        GridMarket("corners_ah", "Handicap asiático de escanteios", "corners", "ah", "corners_ah_books"),
        GridMarket("corners_1x2", "Mais escanteios (1x2)", "corners", "1x2", "corners_1x2_books"),
        GridMarket("cards_ah", "Handicap asiático de cartões", "cards", "ah", "cards_ah_books"),
    )
}

THREE = {"home": "Mandante", "draw": "Empate", "away": "Visitante"}
DC = {"1x": "Mandante ou empate", "12": "Mandante ou visitante", "x2": "Empate ou visitante"}
DC_PARTS = {"1x": ("home", "draw"), "12": ("home", "away"), "x2": ("draw", "away")}


def _br(x: float) -> str:
    return f"{x:+g}".replace(".", ",") if x else "0"


def grid_for(db: Session, match_id: int, base: str) -> np.ndarray | None:
    home = db.get(LineProjection, (match_id, f"home_{base}"))
    away = db.get(LineProjection, (match_id, f"away_{base}"))
    if home is None or away is None:
        return None
    return grid_markets.matrix(home.lam, home.alpha, away.lam, away.alpha, SIGMA[base], GRID_SIZE[base])


def price_row(
    db: Session, match_id: int, market: GridMarket, sources: tuple[str, ...] = lines.PRICE_SOURCES
) -> PrematchOdds | None:
    rows = [db.get(PrematchOdds, (match_id, s)) for s in sources]
    found = [r for r in rows if r is not None and (r.prices or {}).get(market.book_key)]
    return max(found, key=lambda r: as_utc(r.captured_at)) if found else None


def book_quotes(row: PrematchOdds | None, market: GridMarket) -> tuple[str | None, Any]:
    """(casa de referência, preços dela): Pinnacle primeiro, depois a ordem de `lines.BOOK_ORDER`."""
    books = ((row.prices or {}).get(market.book_key) or {}) if row is not None else {}
    ref = lines._reference_book(books) if books else None
    return ref, (books.get(ref) if ref else None)


def _pick(line: float | None, side: str, label: str, odd: float, model: float, fair: float) -> dict[str, Any]:
    edge = model - fair
    return {
        "line": line,
        "side": side,
        "selection_label": label,
        "odd": odd,
        "model": round(model, 4),
        "fair_odd": round(1 / model, 2) if model > 0.01 else None,
        "market_prob": round(fair, 4),
        "edge": round(edge, 4),
        "value": bool(edge >= lines.VALUE_EDGE and lines.ODDS_RANGE[0] <= odd <= lines.ODDS_RANGE[1]),
    }


def _effective(grid: np.ndarray, market: str, line: float, side: str) -> float:
    won, lost = grid_markets.won_lost(grid, market, line, side)
    return won / (won + lost) if won + lost > 0 else 0.5


def picks(market: GridMarket, grid: np.ndarray, quotes: Any) -> list[dict[str, Any]]:
    """Os lados de cada linha com preço da casa, no formato de `lines.picks` (mais o rótulo da seleção)."""
    out: list[dict[str, Any]] = []
    if not quotes:
        return out
    if market.kind in ("ah", "ou"):
        names = ("home", "away") if market.kind == "ah" else ("over", "under")
        for key, quote in sorted(quotes.items(), key=lambda kv: float(kv[0])):
            line = float(key)
            if market.kind == "ou" and line <= 0:
                continue
            fair = odds_math.fair_probabilities([quote[names[0]], quote[names[1]]])
            for i, side in enumerate(names):
                if market.kind == "ah":
                    label = f"Mandante {_br(line)}" if side == "home" else f"Visitante {_br(-line)}"
                else:
                    label = f"{'Mais' if side == 'over' else 'Menos'} de {f'{line:g}'.replace('.', ',')}"
                out.append(_pick(line, side, label, quote[side], _effective(grid, market.kind, line, side), fair[i]))
        return out
    if market.kind == "1x2":
        model = dict(zip(("home", "draw", "away"), grid_markets.three_way(grid), strict=True))
        fair = odds_math.fair_probabilities([quotes["home"], quotes["draw"], quotes["away"]])
        for i, side in enumerate(("home", "draw", "away")):
            out.append(_pick(None, side, THREE[side], quotes[side], model[side], fair[i]))
        return out
    if market.kind == "dc":
        three = dict(zip(("home", "draw", "away"), grid_markets.three_way(grid), strict=True))
        sides = ("1x", "12", "x2")
        implied = [1 / quotes[s] for s in sides]
        total = sum(implied)
        for s, p in zip(sides, implied, strict=True):
            out.append(_pick(None, s, DC[s], quotes[s], sum(three[k] for k in DC_PARTS[s]), 2 * p / total))
        return out
    if market.kind == "btts":
        yes = float(grid[1:, 1:].sum())
        fair = odds_math.fair_probabilities([quotes["yes"], quotes["no"]])
        out.append(_pick(None, "yes", "Ambos marcam: sim", quotes["yes"], yes, fair[0]))
        out.append(_pick(None, "no", "Ambos marcam: não", quotes["no"], 1 - yes, fair[1]))
    return out


def final_snapshot(db: Session, match_id: int) -> LiveSnapshot | None:
    """A foto final do ao vivo (status FT), se a última foto do jogo for ela."""
    last = db.scalars(
        select(LiveSnapshot)
        .where(LiveSnapshot.match_id == match_id, LiveSnapshot.source == "api_football")
        .order_by(LiveSnapshot.captured_at.desc())
        .limit(1)
    ).first()
    return last if last is not None and last.status == "FT" else None


def actual_counts(db: Session, match: Match, base: str) -> tuple[int, int] | None:
    """Contagem real de cada time, como a casa liquida (90 minutos; cartões: amarelo 1, vermelho 2)."""
    if base == "goals":
        final = final_snapshot(db, match.id)
        if final is not None and final.home_goals is not None and final.away_goals is not None:
            return final.home_goals, final.away_goals  # placar da foto final do ao vivo (o calendário atrasa até 1 h)
        if match.home_goals is None or match.away_goals is None:
            return None
        return match.home_goals, match.away_goals
    if base == "corners":
        from intellisports.services import line_value_protocol as lvp  # tardia: o protocolo importa este módulo

        home, away = lvp._total(db, match, "home_corners"), lvp._total(db, match, "away_corners")
        return (home, away) if home is not None and away is not None else None
    if base == "shots_on":  # foto final do ao vivo (como o estudo dos chutes no gol); sem ela, a coluna do jogo
        snap = final_snapshot(db, match.id)
        if snap is not None:
            stats = snap.stats or {}
            return int(stats.get("home", {}).get("shots_on", 0) or 0), int(
                stats.get("away", {}).get("shots_on", 0) or 0
            )
        return lines.MARKETS["shots_on"].count(match)
    from intellisports.services import line_value_protocol as lvp

    last, is_final = lvp.live_final(db, match.id)
    # Eventos só valem com a foto final (ou sem ao vivo): foto parada no meio do jogo = eventos incompletos.
    events = alerts._card_events(db, match.id) if is_final or last is None else []
    if events:
        return (
            alerts.card_points([e for e in events if e.side == "home"]),
            alerts.card_points([e for e in events if e.side == "away"]),
        )
    counted = lines.MARKETS["cards"].count(match)
    if counted:
        return counted
    return (0, 0) if alerts.no_cards_at_final(db, match.id) else None


def live_counts(db: Session, match: Match, base: str) -> tuple[int, int, int] | None:
    """Contagem de cada time até agora, pela última foto do ao vivo (gols, escanteios) e pelos eventos (cartões, na
    conta da casa), com o minuto. None sem foto do ao vivo."""
    last = db.scalars(
        select(LiveSnapshot)
        .where(LiveSnapshot.match_id == match.id, LiveSnapshot.source == "api_football")
        .order_by(LiveSnapshot.captured_at.desc())
        .limit(1)
    ).first()
    if last is None:
        return None
    minute = int(last.minute or 0)
    if base == "goals":
        return int(last.home_goals or 0), int(last.away_goals or 0), minute
    if base in ("corners", "shots_on"):
        stats = last.stats or {}
        return (
            int(stats.get("home", {}).get(base, 0) or 0),
            int(stats.get("away", {}).get(base, 0) or 0),
            minute,
        )
    events = alerts._card_events(db, match.id)
    return (
        alerts.card_points([e for e in events if e.side == "home"]),
        alerts.card_points([e for e in events if e.side == "away"]),
        minute,
    )


def profit(market: GridMarket, line: float | None, side: str, odd: float, home: int, away: int) -> float:
    """Lucro de 1 unidade (devolução e meia aposta pela liquidação do Avaliador)."""
    if market.kind == "ah":
        return settlement.profit("ah", float(line or 0.0), side, odd, home, away)
    if market.kind == "ou":
        return settlement.profit("ou", float(line or 0.0), side, odd, home, away)
    if market.kind == "1x2":
        return settlement.profit("1x2", 0.0, side, odd, home, away)
    if market.kind == "dc":
        result = "home" if home > away else ("away" if away > home else "draw")
        return odd - 1.0 if result in DC_PARTS[side] else -1.0
    both = home > 0 and away > 0
    return odd - 1.0 if (side == "yes") == both else -1.0


def board(db: Session, match_id: int, table: dict[str, tuple[float, float]] | None = None) -> list[dict[str, Any]]:
    """Todos os mercados por placar de um jogo com preço: as escolhas (com a correção de calibração em vigor), com
    a casa e o horário do preço."""
    from intellisports.services import calibration  # tardia: a calibração importa este módulo

    table = calibration.corrections(db) if table is None else table
    out = []
    grids: dict[str, np.ndarray | None] = {}
    for market in GRID_MARKETS.values():
        row = price_row(db, match_id, market)
        ref, quotes = book_quotes(row, market)
        if not quotes:
            continue
        if market.base not in grids:
            grids[market.base] = grid_for(db, match_id, market.base)
        grid = grids[market.base]
        if grid is None:
            continue
        for p in calibration.correct(market.key, picks(market, grid, quotes), table):
            out.append(
                {
                    **p,
                    "market": market.key,
                    "market_name": market.name,
                    "book": ref,
                    "price_at": as_utc(row.captured_at).isoformat() if row else None,
                }
            )
    return out
