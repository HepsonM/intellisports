"""Tela Futebol › Clubes (redesenho de 02/12/2026, opção B): um time de cada vez, em todas as competições.

Lista: um clube uma vez só, na liga nacional dele (as copas ficam para quem não tem liga acompanhada), com posição,
forma e próximo jogo. Clube, em passos: Visão geral, Números (a favor e contra por jogo contra a média da liga), Jogos,
Elenco (números do nosso banco por jogador) e Padrões (por minuto, primeiro gol, contra fortes e fracos).

Tudo do banco, sem requisição nova (o elenco da API-Football, com cache de 7 dias, só completa quem ainda não jogou).
Descrição, não sinal: nenhuma odd, nenhuma linha de mercado.
"""

import html
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from intellisports.models import Match, PlayerMatchStat, Team, as_utc
from intellisports.services import league_board
from intellisports.services.explore import COMPETITIONS, ORDER, db_season, recent_games
from intellisports.services.games import COUNTRY_PT
from intellisports.services.leagues import CUPS as LEAGUE_CUPS

DOMESTIC = tuple(c for c in ORDER if c not in LEAGUE_CUPS)
CUPS = tuple(c for c in ORDER if c in LEAGUE_CUPS)
SEASON_WINDOW = timedelta(days=330)


def _name(code: str) -> str:
    return COMPETITIONS[code].name if code in COMPETITIONS else code


def _season_matches(db: Session, code: str) -> list[Match]:
    league = COMPETITIONS[code]
    return list(db.scalars(select(Match).where(Match.league == code, Match.season.like(f"{db_season(league)}%"))))


def home_league(db: Session, team_id: int) -> str | None:
    """A liga nacional do time na temporada atual (a primeira das acompanhadas em que ele joga)."""
    for code in DOMESTIC:
        season = db_season(COMPETITIONS[code])
        found = db.scalar(
            select(Match.id)
            .where(Match.league == code, Match.season == season,
                   or_(Match.home_team_id == team_id, Match.away_team_id == team_id))
            .limit(1)
        )  # fmt: skip
        if found:
            return code
    return None


def _ranks(db: Session, code: str) -> dict[int, int]:
    """Posição de cada time do banco pela tabela montada com os resultados da temporada (sem requisição)."""
    table = league_board._db_table(db, code)
    order = sorted(table, key=lambda t: (-table[t][0], -table[t][1]))
    return {t: i + 1 for i, t in enumerate(order)}


def _form(games: list[Match], team_id: int, n: int = 5) -> list[str]:
    out = []
    for m in [g for g in games if g.status == "finished" and g.home_goals is not None][-n:]:
        mine, theirs = (m.home_goals, m.away_goals) if m.home_team_id == team_id else (m.away_goals, m.home_goals)
        out.append("V" if (mine or 0) > (theirs or 0) else "E" if mine == theirs else "D")
    return out  # do mais antigo ao mais recente


# --- Lista ------------------------------------------------------------------------------------------------------------


def index(db: Session, code: str, now: datetime) -> dict[str, Any]:
    """Os clubes de uma competição, um por linha. Numa copa, só os que não têm liga nacional acompanhada."""
    matches = sorted(_season_matches(db, code), key=lambda m: as_utc(m.kickoff_utc))
    ids = {m.home_team_id for m in matches} | {m.away_team_id for m in matches}
    if code in CUPS:
        ids = {t for t in ids if home_league(db, t) is None}
    teams = {t.id: t for t in db.scalars(select(Team).where(Team.id.in_(ids)))} if ids else {}
    ranks = _ranks(db, code) if code not in CUPS else {}
    upcoming = list(
        db.scalars(
            select(Match)
            .where(or_(Match.home_team_id.in_(ids), Match.away_team_id.in_(ids)), Match.status == "scheduled",
                   Match.kickoff_utc > now)
            .order_by(Match.kickoff_utc)
        )
    ) if ids else []  # fmt: skip
    names = {t.id: t.name for t in db.scalars(select(Team).where(Team.id.in_(
        {m.home_team_id for m in upcoming} | {m.away_team_id for m in upcoming})))} if upcoming else {}  # fmt: skip
    rows = []
    for tid, team in teams.items():
        mine = [m for m in matches if tid in (m.home_team_id, m.away_team_id)]
        nxt = next((m for m in upcoming if tid in (m.home_team_id, m.away_team_id)), None)
        rows.append({
            "id": tid, "name": team.name, "api_id": team.api_football_id, "position": ranks.get(tid),
            "form": _form(mine, tid),
            "next": {
                "match_id": nxt.id, "kickoff": as_utc(nxt.kickoff_utc).isoformat(), "competition": _name(nxt.league),
                "home": nxt.home_team_id == tid,
                "opponent": names.get(nxt.away_team_id if nxt.home_team_id == tid else nxt.home_team_id, ""),
            } if nxt else None,
        })  # fmt: skip
    rows.sort(key=lambda r: (r["position"] or 99, r["name"]))
    return {"code": code, "name": _name(code), "cup": code in CUPS, "clubs": rows}


# --- Clube: cabeçalho e visão geral -----------------------------------------------------------------------------------


def _team_games(db: Session, team_id: int, comp: str, league: str | None) -> list[Match]:
    """Jogos encerrados do time na temporada: só a liga nacional ("league") ou todas as competições ("all")."""
    q = select(Match).where(
        or_(Match.home_team_id == team_id, Match.away_team_id == team_id),
        Match.status == "finished",
        Match.home_goals.is_not(None),
    )
    if comp == "league" and league:
        q = q.where(Match.league == league, Match.season == db_season(COMPETITIONS[league]))
    else:
        q = q.where(Match.kickoff_utc >= datetime.now(UTC) - SEASON_WINDOW)
    return list(db.scalars(q.order_by(Match.kickoff_utc, Match.id)))


def header(db: Session, team: Team, now: datetime) -> dict[str, Any]:
    league = home_league(db, team.id)
    stakes = None
    position = None
    if league:
        ranks = _ranks(db, league)
        position = ranks.get(team.id)
        table = league_board._db_table(db, league)
        stakes = league_board.stakes(league, table).get(team.id)
    played = db.scalars(
        select(Match.league).where(or_(Match.home_team_id == team.id, Match.away_team_id == team.id),
                                   Match.kickoff_utc >= now - SEASON_WINDOW).distinct()
    ).all()  # fmt: skip
    return {
        "id": team.id, "name": team.name, "api_id": team.api_football_id,
        "country": COUNTRY_PT.get(team.country, team.country), "league": league,
        "league_name": _name(league) if league else None, "position": position, "stakes": stakes,
        "competitions": [{"code": c, "name": _name(c)} for c in ORDER if c in played],
    }  # fmt: skip


def overview(db: Session, team: Team, now: datetime) -> dict[str, Any]:
    """Forma (10 últimos, todas as competições, do mais antigo ao mais recente), próximos jogos com descanso e o que
    cada lado ainda disputa, e quatro números contra a média da liga."""
    form = list(reversed(recent_games(db, team.id, now, 10)))
    upcoming = list(
        db.scalars(
            select(Match)
            .where(or_(Match.home_team_id == team.id, Match.away_team_id == team.id), Match.status != "finished",
                   Match.kickoff_utc > now - timedelta(hours=3))
            .order_by(Match.kickoff_utc)
            .limit(5)
        )
    )  # fmt: skip
    names = {t.id: t.name for t in db.scalars(select(Team).where(Team.id.in_(
        {m.home_team_id for m in upcoming} | {m.away_team_id for m in upcoming})))} if upcoming else {}  # fmt: skip
    last = form[-1].kickoff_utc if form else None
    games = []
    for m in upcoming:
        home = m.home_team_id == team.id
        kickoff = as_utc(m.kickoff_utc)
        rest = (kickoff - last).days if last else None
        last = kickoff
        st = league_board.match_stakes(db, m)
        games.append({
            "match_id": m.id, "kickoff": kickoff.isoformat(), "status": m.status, "competition": _name(m.league),
            "home": home, "opponent": names.get(m.away_team_id if home else m.home_team_id, ""), "rest_days": rest,
            "mine": (st or {}).get("home" if home else "away", {}).get("text"),
            "theirs": (st or {}).get("away" if home else "home", {}).get("text"),
        })  # fmt: skip
    league = home_league(db, team.id)
    key = numbers(db, team, "league", "all", "season", ("goals", "shots_on", "corners", "cards")) if league else None
    return {
        "form": [
            {
                "kickoff": g.kickoff_utc.isoformat(),
                "competition": g.competition,
                "home": g.home,
                "opponent": g.opponent,
                "score": f"{g.goals_for}-{g.goals_against}",
                "result": g.result,
                "match_id": g.match_id,
            }
            for g in form
        ],  # fmt: skip
        "upcoming": games,
        "key_numbers": key,
    }


# --- Números ----------------------------------------------------------------------------------------------------------


def numbers(
    db: Session, team: Team, comp: str = "league", venue: str = "all", period: str = "season",
    stats: tuple[str, ...] = tuple(league_board.STATS),
) -> dict[str, Any]:  # fmt: skip
    """A favor e contra por jogo em cada estatística, com a média por time da liga na mesma temporada."""
    league = home_league(db, team.id)
    games = _team_games(db, team.id, comp, league)
    if venue in ("home", "away"):
        games = [m for m in games if (m.home_team_id == team.id) == (venue == "home")]
    n = league_board.PERIODS.get(period)
    if n:
        games = games[-n:]
    league_games = league_board._finished(db, league, [db_season(COMPETITIONS[league])]) if league else []
    rows = []
    for stat in stats:
        label, read = league_board.STATS[stat]
        pairs = []
        for m in games:
            side = "home" if m.home_team_id == team.id else "away"
            f, a = read(m, side), read(m, "away" if side == "home" else "home")
            if f is not None and a is not None:
                pairs.append((float(f), float(a)))
        league_values = [float(v) for m in league_games for s in ("home", "away") if (v := read(m, s)) is not None]
        rows.append({
            "stat": stat, "label": label, "games": len(pairs),
            "for": league_board._avg([f for f, _ in pairs]), "against": league_board._avg([a for _, a in pairs]),
            "league_avg": league_board._avg(league_values), "form": [f for f, _ in pairs[-10:]],
        })  # fmt: skip
    return {"comp": comp, "venue": venue, "period": period, "games": len(games), "league": league,
            "league_name": _name(league) if league else None, "rows": rows}  # fmt: skip


# --- Jogos ------------------------------------------------------------------------------------------------------------


def games(db: Session, team: Team, now: datetime, comp: str = "all", venue: str = "all") -> dict[str, Any]:
    """Jogos da temporada com placar, intervalo e os números a favor e contra; os de fora do banco (copas trazidas da
    API) entram só com o placar."""
    league = home_league(db, team.id)
    rows: list[dict[str, Any]] = []
    matches = _team_games(db, team.id, "league" if comp == "league" else "all", league)
    if comp not in ("league", "all"):
        matches = [m for m in matches if m.league == comp]
    names = {t.id: t.name for t in db.scalars(select(Team).where(Team.id.in_(
        {m.home_team_id for m in matches} | {m.away_team_id for m in matches})))} if matches else {}  # fmt: skip
    for m in matches:
        home = m.home_team_id == team.id
        side, other = ("home", "away") if home else ("away", "home")
        if venue in ("home", "away") and side != venue:
            continue

        def pair(stat: str, m: Match = m, side: str = side, other: str = other) -> list[float | None]:
            read = league_board.STATS[stat][1]
            return [read(m, side), read(m, other)]

        ht = (m.home_goals_ht, m.away_goals_ht) if home else (m.away_goals_ht, m.home_goals_ht)
        rows.append({
            "match_id": m.id, "kickoff": as_utc(m.kickoff_utc).isoformat(), "competition": _name(m.league),
            "code": m.league, "home": home, "opponent": names.get(m.away_team_id if home else m.home_team_id, ""),
            "goals": pair("goals"), "ht": list(ht) if ht[0] is not None else None, "xg": pair("xg"),
            "shots": pair("shots"), "corners": pair("corners"), "cards": pair("cards"),
        })  # fmt: skip
    if not rows and comp == "all":  # time de copa: só os placares trazidos da API-Football
        for g in reversed(recent_games(db, team.id, now, 20)):
            if venue in ("home", "away") and g.home != (venue == "home"):
                continue
            rows.append({"match_id": g.match_id, "kickoff": g.kickoff_utc.isoformat(), "competition": g.competition,
                         "code": None, "home": g.home, "opponent": g.opponent,
                         "goals": [g.goals_for, g.goals_against], "ht": None, "xg": [None, None],
                         "shots": [None, None], "corners": [None, None], "cards": [None, None]})  # fmt: skip
    rows.reverse()  # mais recente primeiro (lista para consultar)
    comps = sorted({(r["code"], r["competition"]) for r in rows if r["code"]}, key=lambda c: ORDER.index(c[0])
                   if c[0] in ORDER else 99)  # fmt: skip
    return {"games": rows, "competitions": [{"code": c, "name": n} for c, n in comps]}


# --- Elenco -----------------------------------------------------------------------------------------------------------


def squad(db: Session, team: Team, now: datetime, api_squad: list[Any] | None = None) -> dict[str, Any]:
    """Números da temporada de cada jogador pelo nosso banco (todas as competições acompanhadas). Quem está no elenco
    da API-Football e ainda não jogou entra com zero."""
    from intellisports.services.player_props import POSITION_NAMES

    rows: dict[int, dict[str, Any]] = {}
    if team.api_football_id is not None:
        stats = db.scalars(
            select(PlayerMatchStat).where(PlayerMatchStat.team_api_id == team.api_football_id,
                                          PlayerMatchStat.kickoff >= now - SEASON_WINDOW)
            .order_by(PlayerMatchStat.kickoff)
        )  # fmt: skip
        acc: dict[int, dict[str, Any]] = defaultdict(lambda: defaultdict(float))
        for r in stats:
            a = acc[r.player_id]
            a["name"], a["position"] = html.unescape(r.name), r.position or a.get("position")
            a["games"] += 1
            a["starts"] += int(bool(r.starter))
            a["minutes"] += int(r.minutes or 0)
            for k in ("goals", "assists", "shots", "shots_on", "yellow", "red", "fouls_committed", "tackles", "saves"):
                a[k] += int(getattr(r, k) or 0)
            if r.rating:
                a["rating_sum"] += float(r.rating)
                a["rating_n"] += 1
            a["last"] = as_utc(r.kickoff).isoformat()
        for pid, a in acc.items():
            rows[pid] = {
                "player_id": pid, "name": a["name"], "position": a["position"],
                "position_name": POSITION_NAMES.get(a["position"] or "", ""), "games": int(a["games"]),
                "starts": int(a["starts"]), "minutes": int(a["minutes"]),
                **{k: int(a[k]) for k in ("goals", "assists", "shots", "shots_on", "yellow", "red", "fouls_committed",
                                           "tackles", "saves")},
                "rating": round(a["rating_sum"] / a["rating_n"], 2) if a["rating_n"] else None, "last": a["last"],
                "age": None, "number": None,
            }  # fmt: skip
    for p in api_squad or []:
        row = rows.get(p.id)
        if row is None:
            rows[p.id] = {"player_id": p.id, "name": p.name, "position": None, "position_name": p.position,
                          "games": 0, "starts": 0, "minutes": 0, "goals": 0, "assists": 0, "shots": 0, "shots_on": 0,
                          "yellow": 0, "red": 0, "fouls_committed": 0, "tackles": 0, "saves": 0, "rating": None,
                          "last": None, "age": p.age, "number": p.number}  # fmt: skip
        else:
            row.update(age=p.age, number=p.number)
    out = sorted(rows.values(), key=lambda r: (-r["minutes"], r["name"]))
    return {"players": out, "games": max((r["games"] for r in out), default=0)}


# --- Padrões ----------------------------------------------------------------------------------------------------------

BUCKETS = ((1, 15, "1–15"), (16, 30, "16–30"), (31, 45, "31–45+"), (46, 60, "46–60"), (61, 75, "61–75"),
           (76, 200, "76–90+"))  # fmt: skip
GOAL_DETAILS = ("Normal Goal", "Penalty", "Own Goal")  # pênalti perdido não é gol


def _goal_timeline(db: Session, matches: list[Match]) -> dict[int, list[tuple[float, str]]]:
    """Gols de cada jogo (minuto, lado) pelos eventos; só jogos em que os gols dos eventos batem com o placar (sem isso,
    um gol anulado pelo VAR entraria). Gol contra: a fonte põe o lance no lado de quem foi beneficiado."""
    from intellisports.models import MatchEventHistory

    ids = [m.id for m in matches]
    out: dict[int, list[tuple[float, str]]] = defaultdict(list)
    if not ids:
        return {}
    for e in db.scalars(
        select(MatchEventHistory).where(MatchEventHistory.match_id.in_(ids), MatchEventHistory.type == "Goal",
                                        MatchEventHistory.detail.in_(GOAL_DETAILS))
        .order_by(MatchEventHistory.match_id, MatchEventHistory.minute, MatchEventHistory.extra, MatchEventHistory.id)
    ):  # fmt: skip
        out[e.match_id].append((e.minute + (e.extra or 0) / 100, e.side))
    valid = {}
    for m in matches:
        goals = out.get(m.id, [])
        if sum(s == "home" for _, s in goals) == m.home_goals and sum(s == "away" for _, s in goals) == m.away_goals:
            valid[m.id] = goals
    return valid


def patterns(db: Session, team: Team, now: datetime, comp: str = "league") -> dict[str, Any]:
    """Como os jogos do time costumam correr: gols por faixa de minuto, quem marca primeiro e o que vem depois,
    viradas, 1º × 2º tempo e desempenho contra a parte de cima, do meio e de baixo da tabela. Descrição com a amostra:
    padrão visto em poucos jogos engana, e virar regra exige pré-registro."""
    league = home_league(db, team.id)
    matches = _team_games(db, team.id, comp, league)
    timeline = _goal_timeline(db, matches)
    by_bucket = {label: [0, 0] for *_, label in BUCKETS}
    first: dict[str, list[int]] = {"scored": [0, 0, 0], "conceded": [0, 0, 0]}  # [V, E, D] depois do 1º gol
    no_goal = 0
    led_not_won = comeback = 0
    for m in matches:
        goals = timeline.get(m.id)
        if goals is None:
            continue
        side = "home" if m.home_team_id == team.id else "away"
        mine, theirs = (m.home_goals, m.away_goals) if side == "home" else (m.away_goals, m.home_goals)
        result = 0 if (mine or 0) > (theirs or 0) else 1 if mine == theirs else 2
        for minute, s in goals:
            label = next(lb for lo, hi, lb in BUCKETS if lo <= max(1, int(minute)) <= hi)
            by_bucket[label][0 if s == side else 1] += 1
        if not goals:
            no_goal += 1
        else:
            key = "scored" if goals[0][1] == side else "conceded"
            first[key][result] += 1
            if key == "conceded" and result == 0:
                comeback += 1
        diff, led = 0, False
        for _, s in goals:
            diff += 1 if s == side else -1
            led = led or diff > 0
        if led and result != 0:
            led_not_won += 1
    with_events = len(timeline)
    # 1º × 2º tempo pelos eventos (o placar do intervalo falta em algumas ligas): gol até os 45+ é do 1º tempo.
    halves = {"first": [0, 0], "second": [0, 0]}  # [a favor, contra]
    for m in matches:
        goals = timeline.get(m.id)
        if goals is None:
            continue
        side = "home" if m.home_team_id == team.id else "away"
        for minute, s_ in goals:
            half = "first" if minute < 46 else "second"
            halves[half][0 if s_ == side else 1] += 1
    tiers: dict[str, list[int]] = {"cima": [0, 0, 0, 0, 0], "meio": [0, 0, 0, 0, 0], "baixo": [0, 0, 0, 0, 0]}
    if league:
        ranks = _ranks(db, league)
        n = len(ranks)
        for m in matches:
            if m.league != league:
                continue
            side = "home" if m.home_team_id == team.id else "away"
            opp = m.away_team_id if side == "home" else m.home_team_id
            r = ranks.get(opp)
            if r is None or n < 6:
                continue
            tier = "cima" if r <= n / 3 else "meio" if r <= 2 * n / 3 else "baixo"
            mine, theirs = (m.home_goals, m.away_goals) if side == "home" else (m.away_goals, m.home_goals)
            row = tiers[tier]
            row[0 if (mine or 0) > (theirs or 0) else 1 if mine == theirs else 2] += 1
            row[3] += int(mine or 0)
            row[4] += int(theirs or 0)
    return {
        "games": len(matches), "with_events": with_events, "comp": comp,
        "league_name": _name(league) if league else None,
        "minutes": [{"label": lb, "for": by_bucket[lb][0], "against": by_bucket[lb][1]} for *_, lb in BUCKETS],
        "first_goal": {"scored": first["scored"], "conceded": first["conceded"], "none": no_goal},
        "comebacks": comeback, "led_not_won": led_not_won,
        "halves": {k: {"for": v[0], "against": v[1], "games": with_events} for k, v in halves.items()},
        "tiers": [{"tier": k, "win": v[0], "draw": v[1], "loss": v[2], "goals_for": v[3], "goals_against": v[4],
                   "games": v[0] + v[1] + v[2]} for k, v in tiers.items()],
    }  # fmt: skip
