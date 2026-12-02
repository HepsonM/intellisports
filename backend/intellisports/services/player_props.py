"""Mercado de jogadores para as telas (30/11/2026): perfil do jogador, props dos jogadores de um jogo e comparação.

Usa a mesma conta da avaliação (`forecasting/player_props.py`), só com jogos anteriores ao apito:
- média da posição na liga (temporada atual e a anterior), por 90 minutos;
- os últimos 8 jogos do time, para a chance de jogar e os minutos;
- o que o adversário cedeu nos últimos 10 jogos e o fator de mando da liga.

A fonte às vezes manda vazio onde seria 0: num jogo em que algum jogador tem a estatística, vazio vale 0; num jogo
em que ninguém tem, a estatística não foi medida e fica de fora. Nada aqui é recomendação: o modelo ainda não foi
comparado com a casa (isso exige pré-registro).
"""

import html
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from intellisports.forecasting import player_props as pp
from intellisports.models import Match, PlayerMatchStat, PrematchOdds, Team, as_utc

STATS = list(pp.STATS)
POSITION_NAMES = {"G": "Goleiro", "D": "Defensor", "M": "Meio-campista", "F": "Atacante"}
PRIOR_WINDOW = timedelta(days=550)  # ~1,5 temporada para a média da posição
RECENT_GAMES = 20
# Estatísticas cobertas pelo "Sub On Play On" da Bet365 em que a vaga foi avaliada no histórico (seção 39).
SLOT_STATS = ("shots", "shots_on", "fouls_committed")
# Odds de jogador gravadas (Bet365, só o lado "N ou mais") por estatística, e as fotos em ordem de preferência: a de
# ~5 min antes do apito, a tirada com a escalação e a de 1 hora antes.
HOUSE_BETS = {"shots": "player_shots_books", "fouls_committed": "player_fouls_books"}
HOUSE_BOOK = "bet365"
HOUSE_SOURCES = ("api_football_close", "api_football_lineup", "api_football")
LINEUP_SOURCE = "api_football_lineup"


def _measured(rows: list[PlayerMatchStat]) -> dict[int, set[str]]:
    """Por jogo, as estatísticas que a fonte mediu (algum jogador com valor)."""
    out: dict[int, set[str]] = defaultdict(set)
    for r in rows:
        for s in STATS:
            if getattr(r, s) is not None:
                out[r.match_id].add(s)
    return out


def _value(r: PlayerMatchStat, stat: str, measured: dict[int, set[str]]) -> float | None:
    if stat not in measured.get(r.match_id, set()):
        return None
    return float(getattr(r, stat) or 0)


def _rows_of_matches(db: Session, match_ids: list[int]) -> list[PlayerMatchStat]:
    if not match_ids:
        return []
    return list(db.scalars(select(PlayerMatchStat).where(PlayerMatchStat.match_id.in_(match_ids))))


def _team_recent_match_ids(db: Session, team_api_id: int, before: datetime, n: int = pp.TEAM_GAMES) -> list[int]:
    return list(
        db.scalars(
            select(PlayerMatchStat.match_id)
            .where(PlayerMatchStat.team_api_id == team_api_id, PlayerMatchStat.kickoff < before)
            .group_by(PlayerMatchStat.match_id, PlayerMatchStat.kickoff)
            .order_by(PlayerMatchStat.kickoff.desc())
            .limit(n)
        )
    )[::-1]


def _priors(db: Session, league: str, before: datetime) -> dict[tuple[str, str], float]:
    """Média por 90 de cada posição na liga (só jogos medidos e anteriores)."""
    rows = db.execute(
        select(
            PlayerMatchStat.position,
            func.sum(PlayerMatchStat.minutes),
            *[func.sum(getattr(PlayerMatchStat, s)) for s in STATS],
            *[func.sum(func.coalesce(PlayerMatchStat.minutes, 0)).filter(getattr(PlayerMatchStat, s).is_not(None))
              for s in STATS],
        ).where(PlayerMatchStat.league == league, PlayerMatchStat.kickoff < before,
                PlayerMatchStat.kickoff >= before - PRIOR_WINDOW).group_by(PlayerMatchStat.position)
    ).all()  # fmt: skip
    out = {}
    for row in rows:
        pos = row[0]
        for k, s in enumerate(STATS):
            total, minutes = row[2 + k], row[2 + len(STATS) + k]
            if pos and minutes:
                out[(pos, s)] = float(total or 0) / float(minutes) * 90
    return out


def _venue(db: Session, league: str, before: datetime) -> dict[tuple[str, str], float]:
    rows = db.execute(
        select(PlayerMatchStat.side, *[func.sum(getattr(PlayerMatchStat, s)) for s in STATS])
        .where(PlayerMatchStat.league == league, PlayerMatchStat.kickoff < before,
               PlayerMatchStat.kickoff >= before - PRIOR_WINDOW)
        .group_by(PlayerMatchStat.side)
    ).all()  # fmt: skip
    sums = {r[0]: r[1:] for r in rows}
    out = {}
    for k, s in enumerate(STATS):
        h = float((sums.get("home") or [0] * len(STATS))[k] or 0)
        a = float((sums.get("away") or [0] * len(STATS))[k] or 0)
        for side, v in (("home", h), ("away", a)):
            out[(side, s)] = 2 * v / (h + a) if h + a > 0 else 1.0
    return out


def _conceded(db: Session, team_api_id: int, before: datetime) -> dict[str, list[float]]:
    """Por estatística, o total dos jogadores adversários em cada um dos últimos 10 jogos do time."""
    ids = _team_recent_match_ids(db, team_api_id, before, 10)
    rows = _rows_of_matches(db, ids)
    measured = _measured(rows)
    out: dict[str, list[float]] = defaultdict(list)
    for mid in ids:
        mine = [r for r in rows if r.match_id == mid]
        opp = [r for r in mine if r.team_api_id != team_api_id]
        for s in STATS:
            if s in measured.get(mid, set()):
                out[s].append(sum(float(getattr(r, s) or 0) for r in opp))
    return out


def _league_conceded(db: Session, league: str, before: datetime) -> dict[str, float]:
    games = db.scalar(
        select(func.count(func.distinct(PlayerMatchStat.match_id))).where(
            PlayerMatchStat.league == league, PlayerMatchStat.kickoff < before,
            PlayerMatchStat.kickoff >= before - PRIOR_WINDOW)
    ) or 0  # fmt: skip
    if not games:
        return {}
    sums = db.execute(
        select(*[func.sum(getattr(PlayerMatchStat, s)) for s in STATS]).where(
            PlayerMatchStat.league == league, PlayerMatchStat.kickoff < before,
            PlayerMatchStat.kickoff >= before - PRIOR_WINDOW)
    ).one()  # fmt: skip
    return {s: float(sums[k] or 0) / games for k, s in enumerate(STATS)}  # por time = jogo inteiro ÷ 2 × 2


def _team_api_ids(db: Session, match: Match) -> tuple[int | None, int | None]:
    home, away = db.get(Team, match.home_team_id), db.get(Team, match.away_team_id)
    return (home.api_football_id if home else None), (away.api_football_id if away else None)


def match_players(db: Session, match_id: int) -> dict[str, Any] | None:
    """Props de todos os jogadores que os dois times vinham usando, para todas as estatísticas, antes do apito."""
    match = db.get(Match, match_id)
    if match is None:
        return None
    kickoff = as_utc(match.kickoff_utc)
    ids = _team_api_ids(db, match)
    priors = _priors(db, match.league, kickoff)
    venue = _venue(db, match.league, kickoff)
    league_conc = _league_conceded(db, match.league, kickoff)
    teams = {db.get(Team, match.home_team_id), db.get(Team, match.away_team_id)}
    names = {t.api_football_id: t.name for t in teams if t is not None}
    out: list[dict[str, Any]] = []
    for side, team_id in (("home", ids[0]), ("away", ids[1])):
        if team_id is None:
            continue
        opp_id = ids[1] if side == "home" else ids[0]
        recent_ids = _team_recent_match_ids(db, team_id, kickoff)
        recent_rows = _rows_of_matches(db, recent_ids)
        games = [{r.player_id: r for r in recent_rows if r.match_id == mid and r.team_api_id == team_id}
                 for mid in recent_ids]  # fmt: skip
        conceded = _conceded(db, opp_id, kickoff) if opp_id else {}
        candidates = {pid for g in games for pid in g}
        for pid in candidates:
            history = _player_rows(db, pid, kickoff, 30)
            measured = _measured(_rows_of_matches(db, [r.match_id for r in history]))
            last = history[-1] if history else None
            pos = next((r.position for r in reversed(history) if r.position), None)
            if pos is None or last is None:
                continue
            team_recent = [((g[pid].starter, float(g[pid].minutes or 0)) if pid in g else (None, 0.0)) for g in games]
            props: dict[str, Any] = {}
            slot: dict[str, Any] = {}
            for s in STATS:
                if s == "saves" and pos != "G":
                    continue
                prior = priors.get((pos, s))
                if prior is None:
                    continue
                apps = [pp.Appearance(float(r.minutes or 0), r.starter, _value(r, s, measured)) for r in history]
                opp = pp.opponent_factor(conceded.get(s, []), league_conc.get(s, 0.0))
                proj = pp.project(s, apps, team_recent, prior, opp, venue.get((side, s), 1.0))
                props[s] = _proj_view(proj)
                if s in SLOT_STATS:  # titular confirmado, pela vaga (regra "Sub On Play On" da Bet365)
                    slot[s] = _proj_view(pp.project_slot(s, apps, team_recent, prior, opp, venue.get((side, s), 1.0)))
            out.append({
                "player_id": pid, "name": html.unescape(last.name), "position": pos,
                "position_name": POSITION_NAMES[pos], "side": side, "team": names.get(team_id, ""),
                "photo": _photo(pid),
                "games_seen": sum(1 for g in games if pid in g), "props": props, "slot": slot,
                # Últimos 10 jogos (do mais antigo ao mais recente): minutos, titular e cada estatística.
                "form": [{"min": int(r.minutes or 0), "st": bool(r.starter),
                          **{s: _value(r, s, measured) for s in STATS}} for r in history[-10:]],
            })  # fmt: skip
    out.sort(key=lambda p: (-(p["props"].get("shots", {}).get("p_start") or 0), p["side"], p["name"]))
    return {"match_id": match_id, "kickoff": kickoff.isoformat(), "players": out, "stats": _stat_meta()}


def _photo(pid: int) -> str:
    return f"https://media.api-sports.io/football/players/{pid}.png"


def _stat_meta() -> list[dict[str, Any]]:
    return [{"key": k, "label": v[0], "lines": list(v[2])} for k, v in pp.STATS.items()]


def _proj_view(p: pp.Projection) -> dict[str, Any]:
    return {
        "expected": p.expected, "p_start": p.p_start, "p_sub": p.p_sub, "expected_minutes": p.expected_minutes,
        "lines": {f"{k:g}": v for k, v in p.lines.items()}, "low": p.low, "high": p.high, "rate90": p.rate90,
        "minutes_seen": p.minutes_seen,
    }  # fmt: skip


def _player_rows(db: Session, player_id: int, before: datetime | None = None, n: int = 40) -> list[PlayerMatchStat]:
    q = select(PlayerMatchStat).where(PlayerMatchStat.player_id == player_id)
    if before is not None:
        q = q.where(PlayerMatchStat.kickoff < before)
    return list(db.scalars(q.order_by(PlayerMatchStat.kickoff.desc()).limit(n)))[::-1]


def profile(db: Session, player_id: int, now: datetime) -> dict[str, Any] | None:
    """Perfil do jogador: médias por jogo e por 90, últimos jogos com o adversário, casa × fora e o próximo jogo."""
    rows = _player_rows(db, player_id, None, 60)
    if not rows:
        return None
    measured = _measured(_rows_of_matches(db, [r.match_id for r in rows]))
    last = rows[-1]
    pos = next((r.position for r in reversed(rows) if r.position), None)
    matches = {m.id: m for m in db.scalars(select(Match).where(Match.id.in_([r.match_id for r in rows])))}
    team_names = {t.id: t.name for t in db.scalars(select(Team).where(Team.id.in_(
        {m.home_team_id for m in matches.values()} | {m.away_team_id for m in matches.values()})))}  # fmt: skip

    def summary(subset: list[PlayerMatchStat]) -> dict[str, Any]:
        out: dict[str, Any] = {"games": len(subset), "minutes": sum(int(r.minutes or 0) for r in subset),
                               "starts": sum(1 for r in subset if r.starter)}  # fmt: skip
        for s in STATS:
            vals = [(v, float(r.minutes or 0)) for r in subset if (v := _value(r, s, measured)) is not None]
            mins = sum(m for _, m in vals)
            out[s] = {"per_game": round(sum(v for v, _ in vals) / len(vals), 2) if vals else None,
                      "per90": round(sum(v for v, _ in vals) / mins * 90, 2) if mins else None}  # fmt: skip
        return out

    games = []
    for r in reversed(rows[-RECENT_GAMES:]):
        m = matches.get(r.match_id)
        if m is None:
            continue
        opp = m.away_team_id if r.side == "home" else m.home_team_id
        games.append({
            "match_id": r.match_id, "kickoff": as_utc(r.kickoff).isoformat(), "league": r.league,
            "home": r.side == "home", "opponent": team_names.get(opp, ""), "starter": r.starter,
            "minutes": r.minutes, **{s: _value(r, s, measured) for s in STATS},
        })  # fmt: skip
    recent10 = rows[-10:]
    team = db.scalar(select(Team).where(Team.api_football_id == last.team_api_id)) if last.team_api_id else None
    nxt = None
    if team is not None:
        nxt_match = db.scalars(
            select(Match).where(
                (Match.home_team_id == team.id) | (Match.away_team_id == team.id),
                Match.status == "scheduled", Match.kickoff_utc > now,
            ).order_by(Match.kickoff_utc).limit(1)
        ).first()  # fmt: skip
        if nxt_match is not None:
            view = match_players(db, nxt_match.id)
            mine = next((p for p in (view or {}).get("players", []) if p["player_id"] == player_id), None)
            other = nxt_match.away_team_id if nxt_match.home_team_id == team.id else nxt_match.home_team_id
            opp_team = db.get(Team, other)
            nxt = {"match_id": nxt_match.id, "kickoff": as_utc(nxt_match.kickoff_utc).isoformat(),
                   "home": nxt_match.home_team_id == team.id, "opponent": opp_team.name if opp_team else "",
                   "props": mine["props"] if mine else None}  # fmt: skip
    return {
        "player_id": player_id, "name": html.unescape(last.name), "photo": _photo(player_id), "position": pos,
        "position_name": POSITION_NAMES.get(pos or "", ""), "team": team.name if team else "",
        "team_id": team.id if team else None, "stats": _stat_meta(),
        "summary": {"last10": summary(recent10), "all": summary(rows),
                    "home": summary([r for r in rows if r.side == "home"]),
                    "away": summary([r for r in rows if r.side == "away"])},
        "games": games, "next": nxt,
    }  # fmt: skip


def compare(db: Session, league: str, stat: str, now: datetime, min_minutes: int = 450, limit: int = 50
            ) -> dict[str, Any]:  # fmt: skip
    """Jogadores de uma liga na temporada (últimos ~10 meses) ordenados por uma estatística por 90 minutos."""
    since = now - timedelta(days=300)
    col = getattr(PlayerMatchStat, stat)
    rows = db.execute(
        select(
            PlayerMatchStat.player_id, func.max(PlayerMatchStat.name), func.max(PlayerMatchStat.position),
            func.max(PlayerMatchStat.team_api_id), func.count(), func.sum(PlayerMatchStat.minutes),
            func.sum(func.coalesce(col, 0)),
        ).where(PlayerMatchStat.league == league, PlayerMatchStat.kickoff >= since)
        .group_by(PlayerMatchStat.player_id)
        .having(func.sum(PlayerMatchStat.minutes) >= min_minutes)
    ).all()  # fmt: skip
    teams = {t.api_football_id: t.name for t in db.scalars(select(Team).where(Team.api_football_id.is_not(None)))}
    out = [
        {"player_id": pid, "name": html.unescape(name or ""), "position": pos,
         "position_name": POSITION_NAMES.get(pos or "", ""), "team": teams.get(tid, ""), "games": games,
         "minutes": int(mins or 0), "total": int(total or 0),
         "per90": round(float(total or 0) / float(mins) * 90, 2) if mins else None,
         "per_game": round(float(total or 0) / games, 2) if games else None}
        for pid, name, pos, tid, games, mins, total in rows
    ]  # fmt: skip
    out.sort(key=lambda r: -(r["per90"] or 0))
    return {"league": league, "stat": stat, "label": pp.STATS[stat][0], "min_minutes": min_minutes,
            "players": out[:limit]}  # fmt: skip


def house_view(db: Session, match: Match, players: list[dict[str, Any]], now: datetime) -> dict[str, Any]:
    """Escalação confirmada (quando já saiu) e, só depois do apito, as odds da Bet365 e o resultado pela vaga.

    Antes do apito as odds ficam escondidas: a tela é consulta, não sugestão de aposta."""
    from intellisports.services import player_props_protocol as ppp  # tardia: o protocolo importa este módulo

    lineup_row = db.get(PrematchOdds, (match.id, LINEUP_SOURCE))
    lineup = ((lineup_row.prices or {}).get("lineup") or {}) if lineup_row is not None else {}
    starters = [int(x) for side in ("home", "away") for x in lineup.get(side) or []]
    out: dict[str, Any] = {
        "starters": starters or None,
        "after_kickoff": now >= as_utc(match.kickoff_utc),
        "source": None,
        "captured_at": None,
        "finished": match.status == "finished",
        "players": {},
    }
    if not out["after_kickoff"]:
        return out

    def has_props(r: PrematchOdds | None) -> bool:
        return r is not None and any(((r.prices or {}).get(k) or {}).get(HOUSE_BOOK) for k in HOUSE_BETS.values())

    row = next((r for src in HOUSE_SOURCES if has_props(r := db.get(PrematchOdds, (match.id, src)))), None)
    if row is None:
        return out
    out["source"], out["captured_at"] = row.source, as_utc(row.captured_at).isoformat()
    rows = list(db.scalars(select(PlayerMatchStat).where(PlayerMatchStat.match_id == match.id)))
    measured = {s for s in HOUSE_BETS if any(getattr(r, s) is not None for r in rows)}
    names = lineup.get("names") or {}

    def surname(name: str) -> str:
        return (ppp._norm(name).split() or [""])[-1]

    surnames = [surname(names.get(str(p["player_id"])) or p["name"]) for p in players]
    for p in players:
        pid = p["player_id"]
        candidates = [p["name"], names.get(str(pid)) or ""]
        unique = surnames.count(surname(candidates[1] or candidates[0])) <= 1
        view: dict[str, Any] = {}
        for stat, key in HOUSE_BETS.items():
            book = ((row.prices or {}).get(key) or {}).get(HOUSE_BOOK) or {}
            book_name = ppp.find_in_book(candidates, book, unique) if book else None
            if book_name is None:
                continue
            item: dict[str, Any] = {"odds": book[book_name]}
            if out["finished"] and stat in measured:
                slot = ppp.slot_total(rows, pid, stat)
                item["actual"] = slot[0] if slot is not None else None  # None: não começou (a casa devolve)
            view[stat] = item
        if view:
            out["players"][str(pid)] = view
    return out
