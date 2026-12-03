"""Tela Futebol › Jogadores (redesenho de 01/12/2026, opção B): abas Jogos, Explorar e Buscar.

- **Jogos:** os jogadores de cada jogo de hoje e dos próximos 3 dias, por jogo e por time, com a projeção do modelo
  (pré-calculada pela tarefa `player_projections`), a forma nos últimos 10 jogos, a escalação confirmada quando sai e,
  depois do jogo, o que cada um fez. A ordem é por time e escalação, nunca por "melhor chance": é estudo, não dica.
- **Explorar:** o histórico inteiro (`player_match_stats`, todas as competições do banco) com filtros de competição,
  estatística, período e linha; mostra a taxa de acerto da linha ("2+ chutes em 6 dos últimos 10").
- **Buscar:** busca pelo nome no nosso banco, sem gastar requisição.

Nenhuma odd aparece aqui (as da casa só na página do jogo, depois do apito).
"""

import html
import unicodedata
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from intellisports.forecasting import player_props as pp
from intellisports.models import Match, PlayerMatchStat, PlayerProjection, PrematchOdds, Team, as_utc
from intellisports.services import injuries, player_props
from intellisports.services.games import BRASILIA, COUNTRY_PT, LEAGUE_ORDER, football_day
from intellisports.services.leagues import LEAGUES, LIVE_ONLY_LEAGUES, RESEARCH_LEAGUES

HORIZON = timedelta(hours=72)
REFRESH_AFTER = timedelta(hours=6)
MAX_PER_RUN = 80
MIN_PLAYING = 0.15
BOARD_DAYS = 4  # hoje e os próximos 3 dias
EXPLORE_WINDOW = timedelta(days=300)  # ~uma temporada
PERIODS = {"season": None, "last10": 10, "last5": 5}
MIN_AVG_MINUTES = 30  # nos últimos 5 ou 10 jogos: sem isso, quem entra do banco domina o "por 90"
ALL_LEAGUES = {**RESEARCH_LEAGUES, **LIVE_ONLY_LEAGUES, **LEAGUES}
EXTRA_NAMES = {"UCL": ("Champions League", "Europe"), "UEL": ("Liga Europa", "Europe")}


def league_info(code: str) -> dict[str, Any]:
    league = ALL_LEAGUES.get(code)
    name, country = (league.name, league.country) if league else EXTRA_NAMES.get(code, (code, ""))
    country_pt = COUNTRY_PT.get(country, country)
    return {"code": code, "name": name, "country": country_pt, "order": LEAGUE_ORDER.get(code, 50)}


# --- Pré-cálculo -----------------------------------------------------------------------------------------------------


def refresh(db: Session, now: datetime) -> str:
    """Projeta os jogos das próximas 72 h que ainda não têm projeção ou cuja projeção passou de 6 h."""
    candidates = db.scalars(
        select(Match)
        .where(
            Match.status == "scheduled",
            Match.api_football_id.is_not(None),
            Match.kickoff_utc > now,
            Match.kickoff_utc <= now + HORIZON,
        )
        .order_by(Match.kickoff_utc, Match.id)
    ).all()
    done = 0
    for match in candidates:
        row = db.get(PlayerProjection, match.id)
        if row is not None and as_utc(row.computed_at) > now - REFRESH_AFTER:
            continue
        view = player_props.match_players(db, match.id)
        if not view or not view.get("players"):
            continue
        row = row or PlayerProjection(match_id=match.id)
        row.computed_at, row.payload = now, view
        db.merge(row)
        db.commit()
        done += 1
        if done >= MAX_PER_RUN:
            break
    return f"{done} jogos projetados de {len(candidates)} nas próximas 72 h"


# --- Aba Jogos -------------------------------------------------------------------------------------------------------


def _starters(db: Session, match_id: int) -> set[int] | None:
    row = db.get(PrematchOdds, (match_id, player_props.LINEUP_SOURCE))
    lineup = ((row.prices or {}).get("lineup") or {}) if row is not None else {}
    ids = {int(p) for side in ("home", "away") for p in lineup.get(side) or []}
    return ids or None


def _actual(db: Session, match_id: int, stat: str) -> dict[int, float | None] | None:
    """O que cada jogador fez no jogo (None = a fonte não mediu); None se os números ainda não chegaram."""
    rows = list(db.scalars(select(PlayerMatchStat).where(PlayerMatchStat.match_id == match_id)))
    if not rows:
        return None
    measured = any(getattr(r, stat) is not None for r in rows)
    return {r.player_id: (float(getattr(r, stat) or 0) if measured else None) for r in rows}


def games_view(db: Session, now: datetime, stat: str, day: int | None = None) -> dict[str, Any]:
    """Um dia por vez (0 = hoje, até 3; sem dia, o primeiro com jogos): ~25 jogadores por time pesam."""
    label, _, lines = pp.STATS[stat]
    start, _ = football_day(now)
    kickoffs = db.scalars(
        select(Match.kickoff_utc)
        .join(PlayerProjection, PlayerProjection.match_id == Match.id)
        .where(Match.kickoff_utc >= start, Match.kickoff_utc < start + timedelta(days=BOARD_DAYS))
    ).all()
    per_day = [0] * BOARD_DAYS
    for k in kickoffs:
        per_day[min(BOARD_DAYS - 1, int((as_utc(k) - start).total_seconds() // 86400))] += 1
    days = [{"offset": i, "date": (start + timedelta(days=i)).astimezone(BRASILIA).date().isoformat(),
             "games": n} for i, n in enumerate(per_day)]  # fmt: skip
    if day is None:
        day = next((i for i, n in enumerate(per_day) if n), 0)
    day = max(0, min(day, BOARD_DAYS - 1))
    day_start = start + timedelta(days=day)
    rows = db.execute(
        select(Match, PlayerProjection)
        .join(PlayerProjection, PlayerProjection.match_id == Match.id)
        .where(Match.kickoff_utc >= day_start, Match.kickoff_utc < day_start + timedelta(days=1))
        .order_by(Match.kickoff_utc, Match.id)
    ).all()
    team_ids = {m.home_team_id for m, _ in rows} | {m.away_team_id for m, _ in rows}
    teams = {t.id: t.name for t in db.scalars(select(Team).where(Team.id.in_(team_ids)))} if team_ids else {}
    out: list[dict[str, Any]] = []
    for match, proj in rows:
        starters = _starters(db, match.id)
        injured = injuries.notes_by_player(db, match.id)  # "out" | "doubtful": só a marca, não muda a projeção
        actual = _actual(db, match.id, stat) if match.status == "finished" else None
        players = []
        for p in (proj.payload or {}).get("players", []):
            prop = (p.get("props") or {}).get(stat)
            if not prop:
                continue
            pid = p["player_id"]
            confirmed = (pid in starters) if starters else None
            played = (pid in actual) if actual is not None else None
            # Quem quase nunca entra (chance de jogar abaixo de 15%) só aparece se foi escalado ou se jogou.
            if prop["p_start"] + prop["p_sub"] < MIN_PLAYING and not confirmed and not played:
                continue
            slot = (p.get("slot") or {}).get(stat)
            form = p.get("form") or []
            players.append({
                "player_id": pid, "name": p["name"], "position": p["position"],
                "position_name": p["position_name"], "side": p["side"], "photo": p.get("photo"),
                "p_start": prop["p_start"], "expected_minutes": prop["expected_minutes"],
                "expected": prop["expected"], "lines": prop["lines"], "low": prop["low"], "high": prop["high"],
                "slot": {"expected": slot["expected"], "lines": slot["lines"]} if slot else None,
                "form": [f.get(stat) for f in form], "form_starter": [bool(f.get("st")) for f in form],
                "confirmed": confirmed, "played": played, "injury": injured.get(pid),
                "actual": actual.get(pid) if actual is not None else None,
            })  # fmt: skip
        if not players:
            continue
        out.append({
            "match_id": match.id, "kickoff": as_utc(match.kickoff_utc).isoformat(), "status": match.status,
            "league": league_info(match.league), "home": teams.get(match.home_team_id, ""),
            "away": teams.get(match.away_team_id, ""), "home_goals": match.home_goals,
            "away_goals": match.away_goals, "lineup": starters is not None, "players_ready": actual is not None,
            "computed_at": as_utc(proj.computed_at).isoformat(), "players": players,
        })  # fmt: skip
    return {
        "stat": stat,
        "label": label,
        "lines": list(lines),
        "matches": out,
        "rare": stat in RARE,
        "day": day,
        "days": days,
        "leaders": _leaders(db, rows, teams),
    }


RARE = {"yellow", "goals", "assists"}  # calibração: o modelo exagera as chances altas nesses eventos
LEADER_STATS = ("shots", "shots_on", "fouls_committed", "fouls_drawn", "tackles", "saves")
LEADER_MIN_START = 0.6  # só quem deve começar jogando (ou já confirmado): reserva com ritmo alto distorce
LEADERS_KEPT = 60  # por estatística, no dia todo (a tela filtra pela competição e mostra 3)


def _leaders(db: Session, rows: Sequence[Any], teams: dict[int, str]) -> dict[str, list[dict[str, Any]]]:
    """Os maiores números esperados pelo modelo no dia, por estatística, nos jogos por começar. Descrição da
    projeção, sem odd: não é sugestão (o modelo de jogadores não provou valor contra a casa)."""
    out: dict[str, list[dict[str, Any]]] = {s: [] for s in LEADER_STATS}
    for match, proj in rows:
        if match.status != "scheduled":
            continue
        starters = _starters(db, match.id)
        injured = injuries.notes_by_player(db, match.id)
        for p in (proj.payload or {}).get("players", []):
            confirmed = (p["player_id"] in starters) if starters else None
            if injured.get(p["player_id"]) == "out":  # fora pela API-Football: não entra nos destaques
                continue
            mine, other = (
                (match.home_team_id, match.away_team_id) if p["side"] == "home"
                else (match.away_team_id, match.home_team_id)
            )  # fmt: skip
            for stat in LEADER_STATS:
                prop = (p.get("props") or {}).get(stat)
                if not prop or confirmed is False or (confirmed is None and prop["p_start"] < LEADER_MIN_START):
                    continue
                first = pp.STATS[stat][2][0]
                out[stat].append({
                    "player_id": p["player_id"], "name": p["name"], "side": p["side"], "match_id": match.id,
                    "team": teams.get(mine, ""), "opponent": teams.get(other, ""), "league": match.league,
                    "expected": prop["expected"], "line": first, "chance": prop["lines"].get(f"{first:g}"),
                    "confirmed": confirmed,
                })  # fmt: skip
    for stat, items in out.items():
        items.sort(key=lambda r: -r["expected"])
        out[stat] = items[:LEADERS_KEPT]
    return out


# --- Aba Explorar ----------------------------------------------------------------------------------------------------


def leagues(db: Session, now: datetime) -> list[dict[str, Any]]:
    rows = db.execute(
        select(PlayerMatchStat.league, func.count(func.distinct(PlayerMatchStat.match_id)))
        .where(PlayerMatchStat.kickoff >= now - EXPLORE_WINDOW)
        .group_by(PlayerMatchStat.league)
    ).all()
    out = [{**league_info(code), "games": int(n)} for code, n in rows if n]
    out.sort(key=lambda x: (x["order"], -x["games"], x["name"]))
    return out


def explore(
    db: Session, league: str, stat: str, now: datetime, period: str = "season", line: float = 0.5,
    min_minutes: int = 450,
) -> dict[str, Any]:  # fmt: skip
    """Jogadores de uma competição na estatística escolhida: por jogo, por 90, taxa de acerto da linha e forma."""
    n_games = PERIODS.get(period)
    rows = list(
        db.scalars(
            select(PlayerMatchStat)
            .where(PlayerMatchStat.league == league, PlayerMatchStat.kickoff >= now - EXPLORE_WINDOW)
            .order_by(PlayerMatchStat.kickoff)
        )
    )
    measured = {r.match_id for r in rows if getattr(r, stat) is not None}
    by_player: dict[int, list[PlayerMatchStat]] = defaultdict(list)
    for r in rows:
        by_player[r.player_id].append(r)
    team_ids = {r.team_api_id for r in rows if r.team_api_id}
    team_names = {t.api_football_id: t.name for t in db.scalars(select(Team).where(Team.api_football_id.in_(team_ids)))}
    out: list[dict[str, Any]] = []
    for pid, mine in by_player.items():
        chosen = mine[-n_games:] if n_games else mine
        if n_games and len(chosen) < max(3, round(n_games * 0.6)):
            continue
        minutes = sum(int(r.minutes or 0) for r in chosen)
        if not n_games and minutes < min_minutes:
            continue
        if n_games and minutes < MIN_AVG_MINUTES * len(chosen):
            continue
        vals = [(float(getattr(r, stat) or 0), int(r.minutes or 0)) for r in chosen if r.match_id in measured]
        if not vals:
            continue
        total = sum(v for v, _ in vals)
        mins = sum(m for _, m in vals)
        last = mine[-1]
        pos = next((r.position for r in reversed(mine) if r.position), None)
        if stat == "saves" and pos != "G":
            continue
        form = [float(getattr(r, stat) or 0) if r.match_id in measured else None for r in mine[-10:]]
        out.append({
            "player_id": pid, "name": html.unescape(last.name), "position": pos,
            "position_name": player_props.POSITION_NAMES.get(pos or "", ""),
            "team": team_names.get(last.team_api_id or 0, ""), "games": len(chosen),
            "starts": sum(1 for r in chosen if r.starter), "minutes": minutes, "total": int(total),
            "per_game": round(total / len(vals), 2), "per90": round(total / mins * 90, 2) if mins else None,
            "hits": sum(1 for v, _ in vals if v > line), "measured": len(vals), "form": form,
        })  # fmt: skip
    out.sort(key=lambda r: (-(r["per90"] or 0), r["name"]))
    return {
        "league": league_info(league), "stat": stat, "label": pp.STATS[stat][0], "period": period, "line": line,
        "lines": list(pp.STATS[stat][2]), "min_minutes": min_minutes, "players": out,
        "teams": sorted({r["team"] for r in out if r["team"]}),
    }  # fmt: skip


# --- Aba Buscar ------------------------------------------------------------------------------------------------------


def local_search(db: Session, q: str, limit: int = 30) -> list[dict[str, Any]]:
    """Jogadores do nosso banco pelo nome (sem requisição), os que jogaram por último primeiro."""
    term = q.strip()
    if len(term) < 2:
        return []
    found = db.execute(
        select(PlayerMatchStat.player_id, func.max(PlayerMatchStat.kickoff), func.count())
        .where(PlayerMatchStat.name.ilike(f"%{term}%"))
        .group_by(PlayerMatchStat.player_id)
        .order_by(func.max(PlayerMatchStat.kickoff).desc())
        .limit(limit * 3)
    ).all()
    out: list[dict[str, Any]] = []
    for pid, last_kickoff, games in found:
        last = db.scalars(
            select(PlayerMatchStat)
            .where(PlayerMatchStat.player_id == pid)
            .order_by(PlayerMatchStat.kickoff.desc())
            .limit(1)
        ).first()
        if last is None:
            continue
        team = db.scalar(select(Team).where(Team.api_football_id == last.team_api_id)) if last.team_api_id else None
        out.append({
            "player_id": pid, "name": html.unescape(last.name), "position": last.position,
            "position_name": player_props.POSITION_NAMES.get(last.position or "", ""),
            "team": team.name if team else "", "league": league_info(last.league)["name"],
            "last_game": as_utc(last_kickoff).isoformat(), "games": int(games),
        })  # fmt: skip
    # Quem tem uma palavra do nome começando pelo termo ("Saka" em "Bukayo Saka") antes de quem só o contém
    # ("Wan-Bissaka"); depois, quem jogou por último.
    want = _plain(term)
    out.sort(key=lambda r: (not any(w.startswith(want) for w in _plain(r["name"]).replace("-", " ").split()),
                            r["last_game"] and -datetime.fromisoformat(r["last_game"]).timestamp()))  # fmt: skip
    return out[:limit]


def _plain(text: str) -> str:
    return unicodedata.normalize("NFD", text).encode("ascii", "ignore").decode().lower()
