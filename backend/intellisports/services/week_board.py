"""Tela Futebol › Jogos da semana (redesenho de 02/12/2026, opção B): vários jogos lado a lado, para comparar e escolher
qual abrir.

Por jogo, uma linha: o que se espera de cartões, escanteios e chutes no gol (modelos de contagem, contra a média da
liga), de gols (o mercado sem margem: o modelo de gols foi reprovado), o árbitro com cartões por jogo contra a liga, o
que cada time ainda disputa, os dias de descanso e se a escalação já saiu. Ao abrir uma linha, "saiu em X de 10" dos
dois times. Nenhuma odd e nenhum "acima da folga": o preço da casa fica só no Pré-jogo do jogo, calibrado.
"""

from collections import defaultdict
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from intellisports.forecasting.counts import RefereeNames
from intellisports.models import LineProjection, Match, PrematchOdds, Team, TeamGame, as_utc
from intellisports.services import league_board, live_model, odds_math
from intellisports.services.explore import COMPETITIONS, db_season
from intellisports.services.games import BRASILIA, football_day
from intellisports.services.leagues import CUPS
from intellisports.services.player_board import league_info

DAYS = 7
STATS = ("cards", "corners", "shots_on")
EARLY_SOURCE = "api_football_early"
LINEUP_SOURCE = "api_football_lineup"
FREQ_GAMES = 10


def _referee_lookup(db: Session, code: str, now: datetime) -> Callable[[str | None], dict[str, Any] | None]:
    """Cartões por jogo de cada árbitro na liga (histórico de 3 temporadas), pelo nome unificado; nome completo
    anunciado ("Paul Tierney") casa com o abreviado do histórico ("P Tierney")."""
    if code not in COMPETITIONS or code in CUPS:
        return lambda name: None
    view = league_board.referees(db, code, now)
    names = RefereeNames()
    by_key: dict[tuple[str, ...], dict[str, Any]] = {}
    for r in view["referees"]:
        key = names.key(code, r["name"])
        names.add(code, key)
        by_key[key] = r

    def find(name: str | None) -> dict[str, Any] | None:
        if not name:
            return None
        k = names.key(code, name)
        if k not in by_key and len(k) >= 2:
            same = [g for g in by_key if len(g) >= 2 and g[-1] == k[-1] and g[0][0] == k[0][0]]
            k = same[0] if len(same) == 1 else k
        r = by_key.get(k)
        if r is None:
            return {"name": name, "games": 0, "cards": None, "league": view["league_cards"]}
        return {"name": name, "games": r["games"], "cards": r["cards"], "league": view["league_cards"]}

    return find


def _goals_expected(db: Session, match: Match) -> float | None:
    """Gols esperados pelo mercado sem margem (1x2 e mais/menos 2,5 da foto antecipada ou da de 1 h antes)."""
    for source in ("api_football", EARLY_SOURCE):
        row = db.get(PrematchOdds, (match.id, source))
        if row is None:
            continue
        for book in ("pinnacle", "market_avg"):
            quoted = (row.prices or {}).get(book) or {}
            winner = quoted.get("1x2")
            if not winner:
                continue
            fair = odds_math.fair_probabilities([winner["home"], winner["draw"], winner["away"]])
            goals = quoted.get("ou2.5")
            over = odds_math.fair_probabilities([goals["over"], goals["under"]])[0] if goals else None
            lh, la = live_model.prematch_lambdas(fair[0], fair[1], fair[2], over)
            return round(lh + la, 2)
    return None


def _recent_kickoffs(db: Session, team_ids: set[int], since: datetime) -> dict[int, list[datetime]]:
    """Datas dos jogos encerrados de cada time desde `since` (banco e jogos trazidos da API), numa consulta só."""
    out: dict[int, list[datetime]] = defaultdict(list)
    if not team_ids:
        return out
    for home_id, away_id, kickoff in db.execute(
        select(Match.home_team_id, Match.away_team_id, Match.kickoff_utc).where(
            or_(Match.home_team_id.in_(team_ids), Match.away_team_id.in_(team_ids)),
            Match.status == "finished",
            Match.kickoff_utc >= since,
        )
    ):
        for tid in (home_id, away_id):
            if tid in team_ids:
                out[tid].append(as_utc(kickoff))
    for tid, kickoff in db.execute(
        select(TeamGame.team_id, TeamGame.kickoff_utc).where(
            TeamGame.team_id.in_(team_ids), TeamGame.kickoff_utc >= since
        )
    ):
        out[tid].append(as_utc(kickoff))
    for v in out.values():
        v.sort()
    return out


def week(db: Session, now: datetime) -> dict[str, Any]:
    start, _ = football_day(now)
    end = start + timedelta(days=DAYS)
    matches = list(
        db.scalars(
            select(Match)
            .where(Match.kickoff_utc >= start, Match.kickoff_utc < end, Match.status.in_(("scheduled", "live")))
            .order_by(Match.kickoff_utc, Match.id)
        )
    )
    ids = [m.id for m in matches]
    projections: dict[int, dict[str, LineProjection]] = defaultdict(dict)
    if ids:
        for p in db.scalars(
            select(LineProjection).where(LineProjection.match_id.in_(ids), LineProjection.market.in_(STATS))
        ):
            projections[p.match_id][p.market] = p
    matches = [m for m in matches if projections.get(m.id)]
    teams = {t.id: t for t in db.scalars(select(Team).where(Team.id.in_(
        {m.home_team_id for m in matches} | {m.away_team_id for m in matches})))} if matches else {}  # fmt: skip
    referees: dict[str, Callable[[str | None], dict[str, Any] | None]] = {}
    goal_means: dict[str, float | None] = {}
    stakes_cache: dict[str, Any] = {}
    kickoffs = _recent_kickoffs(db, set(teams), start - timedelta(days=60))
    rows: list[dict[str, Any]] = []
    for m in matches:
        if m.league not in referees:
            referees[m.league] = _referee_lookup(db, m.league, now)
            season = (
                league_board._finished(db, m.league, [db_season(COMPETITIONS[m.league])])
                if m.league in COMPETITIONS
                else []
            )
            goal_means[m.league] = league_board.numbers(season).get("goals") if season else None
        home, away = teams.get(m.home_team_id), teams.get(m.away_team_id)
        kickoff = as_utc(m.kickoff_utc)
        stakes = league_board.match_stakes(db, m, stakes_cache)
        rest = {}
        for side, tid in (("home", m.home_team_id), ("away", m.away_team_id)):
            before = [k for k in kickoffs.get(tid, []) if k < kickoff]
            rest[side] = (kickoff - before[-1]).days if before else None
        expected: dict[str, dict[str, float | None]] = {
            stat: {"value": round(p.lam, 2), "league": round(p.league_mean, 2)} for stat, p in projections[m.id].items()
        }
        expected["goals"] = {"value": _goals_expected(db, m), "league": goal_means.get(m.league)}
        rows.append({
            "match_id": m.id, "kickoff": kickoff.isoformat(), "status": m.status,
            "day": (kickoff - start).days, "league": league_info(m.league),
            "home": home.name if home else "", "away": away.name if away else "",
            "home_id": m.home_team_id, "away_id": m.away_team_id,
            "home_api_id": home.api_football_id if home else None,
            "away_api_id": away.api_football_id if away else None,
            "expected": expected, "referee": referees[m.league](m.referee),
            "stakes": {s_: stakes[s_].get("text") for s_ in ("home", "away")} if stakes else None,
            "rest": rest, "lineup": db.get(PrematchOdds, (m.id, LINEUP_SOURCE)) is not None,
        })  # fmt: skip
    counts = [0] * DAYS
    for r in rows:
        counts[min(DAYS - 1, int(r["day"]))] += 1
    days = [{"offset": i, "date": (start + timedelta(days=i)).astimezone(BRASILIA).date().isoformat(), "games": n}
            for i, n in enumerate(counts)]  # fmt: skip
    return {"days": days, "games": rows}


# --- "Saiu em X de 10" ------------------------------------------------------------------------------------------------


def frequencies(db: Session, match: Match) -> dict[str, Any]:
    """Para cada estatística, quantas vezes o total do jogo passou da linha (a média da liga arredondada para baixo +
    0,5) nos últimos 10 jogos do mandante em casa e do visitante fora. Gols: mais de 2,5 e ambos marcam. Descrição com
    a amostra; 10 jogos dão uma margem de erro de ~±30 pontos."""
    kickoff = as_utc(match.kickoff_utc)
    lines: dict[str, float] = {"goals": 2.5}
    for p in db.scalars(select(LineProjection).where(LineProjection.match_id == match.id,
                                                    LineProjection.market.in_(STATS))):  # fmt: skip
        lines[p.market] = int(p.league_mean) + 0.5
    readers = {"goals": "goals", "cards": "cards", "corners": "corners", "shots_on": "shots_on"}

    def side_games(team_id: int, home: bool) -> list[Match]:
        col = Match.home_team_id if home else Match.away_team_id
        return list(
            db.scalars(
                select(Match)
                .where(col == team_id, Match.status == "finished", Match.home_goals.is_not(None),
                       Match.kickoff_utc < kickoff)
                .order_by(Match.kickoff_utc.desc())
                .limit(FREQ_GAMES)
            )
        )  # fmt: skip

    out: dict[str, Any] = {"lines": lines, "home": {}, "away": {}}
    for side, team_id, home in (("home", match.home_team_id, True), ("away", match.away_team_id, False)):
        games = side_games(team_id, home)
        for stat, line in lines.items():
            read = league_board.STATS[readers[stat]][1]
            totals = [float(h) + float(a) for g in games if (h := read(g, "home")) is not None
                      and (a := read(g, "away")) is not None]  # fmt: skip
            out[side][stat] = {"hits": sum(1 for t in totals if t > line), "games": len(totals)}
        both = [g for g in games if g.home_goals is not None]
        out[side]["btts"] = {"hits": sum(1 for g in both if (g.home_goals or 0) > 0 and (g.away_goals or 0) > 0),
                             "games": len(both)}  # fmt: skip
    return out
