"""Tela da casa lenta (pedido do usuário em 21/12/2026): os próximos jogos em que uma casa comum paga acima do preço
justo da Pinnacle.

Mesma conta do estudo `slow_book_pinnacle_v1` (`slow_book_protocol.options`): chance justa da Pinnacle (margem tirada
proporcionalmente) × melhor odd entre Bet365, William Hill e BetVictor − 1. Aqui com a foto antecipada mais recente
(a cada ~3 h), em todas as competições com odds; o estudo decide uma vez por jogo, na primeira foto, só nas competições
de origem. Só descreve preços: nenhum resultado do estudo aparece (ele continua lacrado até a regra de parada).
"""

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from intellisports.models import Match, PrematchOdds, Team, as_utc
from intellisports.services import prelive_journal, slow_book_protocol
from intellisports.services.leagues import STUDY_LEAGUES

HORIZON = timedelta(hours=48)
SHOW_FROM = -0.01  # mostra também as quase lá (de −1% a +2%), sem marcar como acima da folga


def _label(option: dict[str, Any], home: str, away: str) -> str:
    text = str(option["selection_label"])
    return text.replace("Mandante", home).replace("Visitante", away)


def _sharp_odd(prices: dict[str, Any], option: dict[str, Any]) -> float | None:
    book_key = next(k for k, (m, _) in slow_book_protocol.BOOK_MARKETS.items() if m == option["market"])
    sharp = (prices.get(book_key) or {}).get(slow_book_protocol.SHARP) or {}
    if option["kind"] != "1x2":
        sharp = sharp.get(f"{float(option['line']):g}") or {}
    odd = sharp.get(option["side"])
    return float(odd) if odd else None


def board(db: Session, user_id: uuid.UUID, now: datetime) -> dict[str, Any]:
    home, away = aliased(Team), aliased(Team)
    rows = db.execute(
        select(Match, home.name, away.name, PrematchOdds)
        .join(home, home.id == Match.home_team_id)
        .join(away, away.id == Match.away_team_id)
        .join(
            PrematchOdds,
            (PrematchOdds.match_id == Match.id) & (PrematchOdds.source == slow_book_protocol.DECISION_SOURCE),
        )  # fmt: skip
        .where(Match.status == "scheduled", Match.kickoff_utc > now, Match.kickoff_utc <= now + HORIZON)
        .order_by(Match.kickoff_utc, Match.id)
    ).all()
    reg = slow_book_protocol.registration(db, user_id)
    decided: dict[str, list[str]] = ((reg.result or {}).get("decided") or {}) if reg is not None else {}
    games = []
    lo, hi = slow_book_protocol.ODDS
    for match, home_name, away_name, photo in rows:
        prices = photo.prices or {}
        best: dict[str, dict[str, Any]] = {}
        for o in slow_book_protocol.options(prices):
            if o["edge"] < SHOW_FROM or not lo <= o["odd"] <= hi:
                continue
            if o["market"] not in best or o["edge"] > best[o["market"]]["edge"]:
                best[o["market"]] = o
        if not best:
            continue
        taken = set(decided.get(str(match.id)) or [])
        options = []
        for o in sorted(best.values(), key=lambda o: -o["edge"]):
            sharp = _sharp_odd(prices, o)
            options.append(
                {
                    "market": o["market"],
                    "market_name": prelive_journal.market_name(o["market"]),
                    "selection": _label(o, home_name, away_name),
                    "book": o["book"],
                    "odd": o["odd"],
                    "sharp_odd": sharp,
                    "fair_odd": round(1 / o["sharp_prob"], 2) if o["sharp_prob"] > 0 else None,
                    "sharp_prob": o["sharp_prob"],
                    "edge": o["edge"],
                    "above": o["edge"] >= slow_book_protocol.MIN_EDGE,
                    "in_study": o["market"] in taken,
                }
            )
        games.append(
            {
                "match_id": match.id,
                "league": match.league,
                "kickoff": as_utc(match.kickoff_utc).isoformat(),
                "home": home_name,
                "away": away_name,
                "photo_at": as_utc(photo.captured_at).isoformat(),
                "study_league": match.league in STUDY_LEAGUES,
                "study_decided": str(match.id) in decided,
                "options": options,
            }
        )
    progress = slow_book_protocol.section(db, user_id, now)
    return {
        "generated_at": now.isoformat(),
        "min_edge": slow_book_protocol.MIN_EDGE,
        "odds_range": [lo, hi],
        "books": list(slow_book_protocol.NAMED),
        "games": games,
        "study": {
            "registered": progress.get("registered", False),
            "collected": progress.get("collected", 0),
            "target": progress.get("target", slow_book_protocol.TARGET),
            "games": progress.get("games", 0),
            "ready": progress.get("ready", False),
        },
    }
