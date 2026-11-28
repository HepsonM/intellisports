"""Tela inicial de Jogadores, só com o nosso banco (sem gastar requisição): em campo agora, destaques de hoje e líderes
da amostra gravada ao vivo (desde 25/11/2026).

Os números de cada jogador vêm da última foto do ao vivo de cada jogo (`stats["players"]`, chaves curtas de
`api_football.parse_players`: g gols, a assistências, sh chutes, sho no gol, yc/rc cartões, fc faltas cometidas, tk
desarmes, sv defesas, min minutos, rating nota). A amostra é parcial (só jogos gravados), e a tela diz isso.
"""

from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from intellisports.models import LiveSnapshot, Match, Team, as_utc
from intellisports.services import games

SAMPLE_SINCE = datetime(2026, 11, 25, tzinfo=UTC)
MIN_MINUTES = 180
TOP = 8


def _last_players(db: Session, match_ids: list[int]) -> dict[int, tuple[LiveSnapshot, dict[str, dict[str, Any]]]]:
    """Por jogo, a foto mais recente que traz jogadores."""
    if not match_ids:
        return {}
    latest = (
        select(LiveSnapshot.match_id, func.max(LiveSnapshot.captured_at).label("at"))
        .where(LiveSnapshot.match_id.in_(match_ids), LiveSnapshot.source == "api_football")
        .group_by(LiveSnapshot.match_id)
        .subquery()
    )
    rows = db.scalars(
        select(LiveSnapshot).join(
            latest, (LiveSnapshot.match_id == latest.c.match_id) & (LiveSnapshot.captured_at == latest.c.at)
        )
    )
    out = {}
    for snap in rows:
        players = (snap.stats or {}).get("players")
        if isinstance(players, dict) and players:
            out[snap.match_id] = (snap, players)
    return out


def _teams(db: Session, matches: list[Match]) -> dict[int, Team]:
    ids = {m.home_team_id for m in matches} | {m.away_team_id for m in matches}
    return {t.id: t for t in db.scalars(select(Team).where(Team.id.in_(ids)))} if ids else {}


def _row(pid: str, p: dict[str, Any], match: Match, teams: dict[int, Team]) -> dict[str, Any]:
    team = teams.get(match.home_team_id if p.get("side") == "home" else match.away_team_id)
    opponent = teams.get(match.away_team_id if p.get("side") == "home" else match.home_team_id)
    return {
        "player_id": int(pid),
        "name": p.get("name") or "?",
        "side": p.get("side"),
        "team": team.name if team else "",
        "team_api_id": team.api_football_id if team else None,
        "opponent": opponent.name if opponent else "",
        "match_id": match.id,
        "goals": int(p.get("g") or 0),
        "assists": int(p.get("a") or 0),
        "shots": int(p.get("sh") or 0),
        "shots_on": int(p.get("sho") or 0),
        "yellow": int(p.get("yc") or 0),
        "red": int(p.get("rc") or 0),
        "fouls": int(p.get("fc") or 0),
        "tackles": int(p.get("tk") or 0),
        "saves": int(p.get("sv") or 0),
        "minutes": int(p.get("min") or 0),
        "rating": float(p["rating"]) if p.get("rating") else None,
    }


def _involvement(r: dict[str, Any]) -> float:
    return float(
        3 * r["goals"] + 2 * r["assists"] + r["shots_on"] + 0.5 * r["shots"] + 0.5 * r["tackles"] + r["red"] * 2
    )


def _top(rows: list[dict[str, Any]], key: str, n: int = TOP) -> list[dict[str, Any]]:
    return sorted((r for r in rows if (r.get(key) or 0) > 0), key=lambda r: -(r.get(key) or 0))[:n]


def highlights(db: Session, now: datetime) -> dict[str, Any]:
    start, end = games.football_day(now)
    today = list(db.scalars(select(Match).where(Match.kickoff_utc >= start, Match.kickoff_utc < end)))
    found = _last_players(db, [m.id for m in today])
    teams = _teams(db, today)
    by_id = {m.id: m for m in today}
    live: list[dict[str, Any]] = []
    today_rows: list[dict[str, Any]] = []
    for match_id, (snap, players) in found.items():
        match = by_id[match_id]
        rows = [_row(pid, p, match, teams) for pid, p in players.items()]
        today_rows.extend(rows)
        if snap.status not in ("FT", "AET", "PEN") and match.status != "finished":
            home, away = teams.get(match.home_team_id), teams.get(match.away_team_id)
            live.append(
                {
                    "match_id": match_id,
                    "home": home.name if home else "",
                    "away": away.name if away else "",
                    "minute": snap.minute,
                    "home_goals": snap.home_goals,
                    "away_goals": snap.away_goals,
                    "players": sorted(rows, key=lambda r: -_involvement(r))[:5],
                }
            )
    live.sort(key=lambda g: -int(g["minute"] or 0))
    for r in today_rows:
        r["cards"] = r["yellow"] + 2 * r["red"]
    return {
        "live": live,
        "today": {
            "goals": _top(today_rows, "goals"),
            "shots_on": _top(today_rows, "shots_on"),
            "cards": _top(today_rows, "cards"),
            "saves": _top(today_rows, "saves"),
            "rating": sorted((r for r in today_rows if r["rating"] and r["minutes"] >= 45), key=lambda r: -r["rating"])[
                :TOP
            ],
        },
        "leaders": leaders(db),
    }


def leaders(db: Session) -> dict[str, Any]:
    """Líderes por 90 minutos na amostra gravada (jogos encerrados desde 25/11, só jogadores com 180+ minutos)."""
    matches = list(
        db.scalars(select(Match).where(Match.kickoff_utc >= SAMPLE_SINCE, Match.kickoff_utc <= datetime.now(UTC)))
    )
    found = _last_players(db, [m.id for m in matches])
    teams = _teams(db, matches)
    by_id = {m.id: m for m in matches}
    totals: dict[int, dict[str, Any]] = defaultdict(lambda: defaultdict(float))
    info: dict[int, dict[str, Any]] = {}
    for match_id, (_, players) in found.items():
        for pid, p in players.items():
            r = _row(pid, p, by_id[match_id], teams)
            t = totals[r["player_id"]]
            for key in ("goals", "assists", "shots", "shots_on", "yellow", "red", "fouls", "tackles", "minutes"):
                t[key] += r[key]
            t["games"] += 1
            info[r["player_id"]] = {k: r[k] for k in ("player_id", "name", "team", "team_api_id")}
    rows = []
    for player, t in totals.items():
        if t["minutes"] < MIN_MINUTES:
            continue
        per90 = 90 / t["minutes"]
        rows.append(
            {
                **info[player],
                "games": int(t["games"]),
                "minutes": int(t["minutes"]),
                "goals": int(t["goals"]),
                "shots_on_p90": round(t["shots_on"] * per90, 2),
                "cards_p90": round((t["yellow"] + 2 * t["red"]) * per90, 2),
                "fouls_p90": round(t["fouls"] * per90, 2),
                "tackles_p90": round(t["tackles"] * per90, 2),
            }
        )
    first = min((as_utc(m.kickoff_utc) for m in matches if m.id in found), default=None)
    return {
        "since": first.isoformat() if first else None,
        "games": len(found),
        "min_minutes": MIN_MINUTES,
        "goals": _top(rows, "goals"),
        "shots_on_p90": _top(rows, "shots_on_p90"),
        "cards_p90": _top(rows, "cards_p90"),
        "fouls_p90": _top(rows, "fouls_p90"),
        "tackles_p90": _top(rows, "tackles_p90"),
    }
