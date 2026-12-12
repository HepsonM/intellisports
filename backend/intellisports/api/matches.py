"""Tela Jogo: tudo de um confronto num lugar só (dados do jogo, resumo de cada mercado, ao vivo e entradas)."""

from typing import Any

from fastapi import APIRouter, status
from sqlalchemy import func, select

from intellisports.api.deps import DbDep, UserDep, fail
from intellisports.models import LineProjection, LiveSnapshot, Match, Team, as_utc
from intellisports.services import entries, grid_lines, lines
from intellisports.services import line_value_protocol as lvp
from intellisports.services.leagues import ALL_LEAGUES, LIVE_ONLY_LEAGUES

router = APIRouter(prefix="/api/matches", tags=["matches"])


@router.get("/{match_id}")
def match_view(match_id: int, db: DbDep, user: UserDep) -> dict[str, Any]:
    match = db.get(Match, match_id)
    if match is None:
        fail(status.HTTP_404_NOT_FOUND, "match_not_found", "Jogo não encontrado.")
    home, away = db.get(Team, match.home_team_id), db.get(Team, match.away_team_id)
    league = ALL_LEAGUES.get(match.league) or LIVE_ONLY_LEAGUES.get(match.league)
    snapshots = db.scalar(select(func.count()).select_from(LiveSnapshot).where(LiveSnapshot.match_id == match_id)) or 0
    markets: list[dict[str, Any]] = []
    for market in lines.MARKETS.values():
        proj = db.get(LineProjection, (match_id, market.key))
        if proj is None:
            continue
        books = lines._book_lines(db, match_id, market)
        ref = lines._reference_book(books)
        rows = lines.ladder(proj.lam, proj.alpha, books.get(ref) if ref else None, market.lines)
        markets.append(
            {
                "key": market.key,
                "name": market.name,
                "unit": market.unit,
                "projection": round(proj.lam, 2),
                "league_mean": round(proj.league_mean, 2),
                "book": ref,
                "value_line": lines.value_line(rows),
                "value_lines": sum(1 for p in lines.picks(rows) if p["value"]),
            }
        )
    # Mercados por placar (handicap, resultado, dupla chance, ambos marcam...): o lado com valor de maior diferença,
    # senão o de maior diferença.
    grid: list[dict[str, Any]] = []
    board = grid_lines.board(db, match_id)
    for key in grid_lines.GRID_MARKETS:
        options = [p for p in board if p["market"] == key]
        if options:
            with_value = [p for p in options if p["value"]]
            best = max(with_value or options, key=lambda p: p["edge"])
            grid.append({**best, "value_lines": len(with_value)})
    match_entries = entries.listing(db, user.id, match_id=match_id)["entries"]
    started = match.status in ("live", "finished")
    last = (
        db.scalars(
            select(LiveSnapshot)
            .where(LiveSnapshot.match_id == match_id, LiveSnapshot.source == "api_football")
            .order_by(LiveSnapshot.captured_at.desc())
            .limit(1)
        ).first()
        if started
        else None
    )
    for item in markets:
        # O que aconteceu (ou até agora): mesma contagem da liquidação dos estudos (cartões na conta da casa).
        item["actual"] = lvp._total(db, match, item["key"], live=True) if started else None
        item["actual_minute"] = last.minute if last is not None and match.status == "live" else None
    return {
        "match_id": match.id,
        "league": match.league,
        "league_name": league.name if league else match.league,
        "season": match.season,
        "kickoff": as_utc(match.kickoff_utc).isoformat(),
        "status": match.status,
        "home": {
            "id": home.id if home else None,
            "name": home.name if home else "",
            "api_id": home.api_football_id if home else None,
        },
        "away": {
            "id": away.id if away else None,
            "name": away.name if away else "",
            "api_id": away.api_football_id if away else None,
        },
        "home_goals": match.home_goals,
        "away_goals": match.away_goals,
        "referee": match.referee,
        "has_live": snapshots > 0,
        "markets": markets,
        "grid": grid,
        "entries": len(match_entries),
    }
