"""Linhas de cartões: projeção do modelo, histórico dos times e preço da casa, para a tela Linhas.

- `project`: a tarefa `card_projections` treina o modelo com todo o histórico encerrado e grava os cartões esperados
  dos jogos dos próximos 7 dias (`CardProjection`). Treinar a cada clique seria lento (~60 mil jogos).
- `upcoming` e `view`: leitura para a tela. A taxa de acerto do passado vem sempre junto do preço: acertar muito não
  é lucro, e o valor só existe quando o modelo passa do mercado sem margem por uma folga.

Estudo: nada aqui é sinal de aposta (o modelo ainda não provou valor contra a odd; isso exige pré-registro).
"""

import math
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

import numpy as np
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, aliased

from intellisports.forecasting import cards
from intellisports.models import CardProjection, Match, PrematchOdds, Team, as_utc
from intellisports.services import odds_math
from intellisports.services.leagues import ALL_LEAGUES, LIVE_ONLY_LEAGUES

HORIZON = timedelta(days=7)
LINES = (2.5, 3.5, 4.5, 5.5, 6.5, 7.5)
VALUE_EDGE = 0.05  # a mesma folga mínima dos sinais (regra 6): abaixo disso, "sem valor"
ODDS_RANGE = (1.40, 5.00)  # faixa do Agente de Risco
SERIES_GAMES = 20
H2H_GAMES = 10
BOOK_ORDER = ("pinnacle", "bet365", "betano", "1xbet")


def load_games(db: Session) -> list[cards.CardGame]:
    """Jogos encerrados com cartões dos dois times (conta da casa: amarelo 1, vermelho 2)."""
    out = []
    query = select(Match).where(Match.status == "finished", Match.home_yellow.is_not(None))
    for m in db.scalars(query):
        if m.away_yellow is None or m.home_red is None or m.away_red is None or m.home_yellow is None:
            continue
        out.append(
            cards.CardGame(
                m.id,
                m.league,
                as_utc(m.kickoff_utc).date(),
                m.home_team_id,
                m.away_team_id,
                cards.card_points(m.home_yellow, m.home_red),
                cards.card_points(m.away_yellow, m.away_red),
                m.home_fouls,
                m.away_fouls,
                m.referee,
            )  # fmt: skip
        )
    return out


def dispersion(y: np.ndarray, mu: np.ndarray) -> float:
    """α da binomial negativa pelo método dos momentos (variância = μ + α μ²)."""
    return max(0.0, float(np.mean((y - mu) ** 2 - mu) / np.mean(mu**2)))


def project(db: Session, now: datetime) -> str:
    """Treina com todo o histórico e grava a projeção dos jogos dos próximos 7 dias. Devolve o resumo."""
    from sklearn.linear_model import PoissonRegressor  # pesado: só na tarefa

    upcoming = list(
        db.scalars(
            select(Match).where(
                Match.status == "scheduled", Match.kickoff_utc >= now, Match.kickoff_utc <= now + HORIZON
            )
        )
    )
    if not upcoming:
        return "nenhum jogo nos próximos 7 dias"
    pending = [
        cards.CardGame(
            m.id, m.league, as_utc(m.kickoff_utc).date(), m.home_team_id, m.away_team_id, -1, -1, None, None, m.referee
        )
        for m in upcoming
    ]
    rows = cards.build_rows([*load_games(db), *pending])
    train = [r for r in rows if r.game.home_cards >= 0]
    x = np.array(cards.matrix(train, cards.FEATURES))
    y = np.array([r.game.total for r in train], dtype=float)
    model = PoissonRegressor(alpha=1e-4, max_iter=500).fit(x, y)
    alpha = dispersion(y, model.predict(x))
    weights = dict(zip(cards.FEATURES, (float(c) for c in model.coef_), strict=True))
    referees = {m.id: m.referee for m in upcoming}
    done = 0
    for row in rows:
        if row.game.home_cards >= 0:
            continue
        lam = float(model.predict(np.array(cards.matrix([row], cards.FEATURES)))[0])
        proj = db.get(CardProjection, row.game.match_id) or CardProjection(match_id=row.game.match_id)
        proj.computed_at, proj.lam, proj.alpha, proj.league_mean = now, lam, alpha, row.league_mean
        proj.referee, proj.referee_games, proj.h2h_games = (
            referees.get(row.game.match_id),
            row.referee_games,
            row.h2h_games,
        )
        proj.factors = {f: {"x": round(row.x[f], 4), "w": round(weights[f], 4)} for f in cards.FEATURES}
        db.merge(proj)
        done += 1
    db.commit()
    skipped = len(upcoming) - done
    return f"{done} jogos projetados" + (f"; {skipped} sem histórico de cartões (copas)" if skipped else "")


def _br(x: float, d: int = 1) -> str:
    return f"{x:.{d}f}".replace(".", ",")


def _book_lines(db: Session, match_id: int) -> dict[str, dict[str, dict[str, float]]]:
    pre = db.get(PrematchOdds, (match_id, "api_football"))
    lines: dict[str, dict[str, dict[str, float]]] = ((pre.prices or {}).get("cards_lines") or {}) if pre else {}
    return lines


def _reference_book(books: dict[str, dict[str, dict[str, float]]]) -> str | None:
    for name in BOOK_ORDER:
        if name in books:
            return name
    return next(iter(books), None)


def ladder(lam: float, alpha: float, book: dict[str, dict[str, float]] | None) -> list[dict[str, Any]]:
    """Por linha: chance do modelo, chance da casa sem margem, diferença e se há valor (folga e faixa de odds)."""
    keys = sorted({*LINES, *(float(k) for k in (book or {}))})
    out = []
    for line in keys:
        model = cards.negbin_over(lam, alpha, line)
        quote = (book or {}).get(f"{line:g}")
        fair = margin = None
        if quote:
            probs = odds_math.fair_probabilities([quote["over"], quote["under"]])
            fair, margin = probs[0], 1 / quote["over"] + 1 / quote["under"] - 1
        edge = model - fair if fair is not None else None
        value = bool(
            edge is not None and quote and edge >= VALUE_EDGE and ODDS_RANGE[0] <= quote["over"] <= ODDS_RANGE[1]
        )
        out.append(
            {
                "line": line,
                "model": round(model, 4),
                "over": quote["over"] if quote else None,
                "under": quote["under"] if quote else None,
                "fair": round(fair, 4) if fair is not None else None,
                "margin": round(margin, 4) if margin is not None else None,
                "edge": round(edge, 4) if edge is not None else None,
                "value": value,
            }
        )
    return out


FACTOR_TEXT = {
    "home_for": ("{home} recebe mais cartões", "{home} recebe menos cartões"),
    "away_for": ("{away} recebe mais cartões", "{away} recebe menos cartões"),
    "home_against": ("Adversários do {home} recebem mais", "Adversários do {home} recebem menos"),
    "away_against": ("Adversários do {away} recebem mais", "Adversários do {away} recebem menos"),
    "home_fouls": ("{home} comete mais faltas", "{home} comete menos faltas"),
    "away_fouls": ("{away} comete mais faltas", "{away} comete menos faltas"),
    "home_fouls_drawn": ("{home} sofre mais faltas", "{home} sofre menos faltas"),
    "away_fouls_drawn": ("{away} sofre mais faltas", "{away} sofre menos faltas"),
}


def factors(proj: CardProjection, home: str, away: str) -> list[dict[str, Any]]:
    """Cada fator em português, com o efeito em % sobre a média da liga; o maior efeito primeiro."""
    out = []
    for name, f in (proj.factors or {}).items():
        if name == "league":
            continue
        effect = math.exp(f["x"] * f["w"]) - 1
        if name == "referee":
            label = (
                f"Árbitro {proj.referee} ({proj.referee_games} jogos)"
                if proj.referee and proj.referee_games
                else ("Árbitro sem histórico" if proj.referee else "Árbitro ainda não anunciado")
            )
        elif name == "h2h":
            label = f"Confronto direto ({proj.h2h_games} jogos)" if proj.h2h_games else "Confronto direto (sem jogos)"
        else:
            up, down = FACTOR_TEXT[name]
            label = (up if f["x"] >= 0 else down).format(home=home, away=away)
        neutral = abs(f["x"]) < 1e-6
        out.append({"key": name, "label": label, "effect": 0.0 if neutral else round(effect, 4), "neutral": neutral})
    out.sort(key=lambda f: -abs(f["effect"]))
    return out


def _team_series(db: Session, team_id: int, before: datetime) -> list[dict[str, Any]]:
    opp_home, opp_away = aliased(Team), aliased(Team)
    query = (
        select(Match, opp_home.name, opp_away.name)
        .join(opp_home, opp_home.id == Match.home_team_id)
        .join(opp_away, opp_away.id == Match.away_team_id)
        .where(
            or_(Match.home_team_id == team_id, Match.away_team_id == team_id),
            Match.status == "finished",
            Match.home_yellow.is_not(None),
            Match.away_yellow.is_not(None),
            Match.kickoff_utc < before,
        )
        .order_by(Match.kickoff_utc.desc())
        .limit(SERIES_GAMES)
    )
    out = []
    for m, home_name, away_name in db.execute(query):
        is_home = m.home_team_id == team_id
        total = cards.card_points(m.home_yellow or 0, m.home_red or 0) + cards.card_points(
            m.away_yellow or 0, m.away_red or 0
        )
        out.append(
            {
                "date": as_utc(m.kickoff_utc).date().isoformat(),
                "opponent": away_name if is_home else home_name,
                "home": is_home,
                "season": m.season,
                "league": m.league,
                "total": total,
                "score": f"{m.home_goals}-{m.away_goals}",
            }
        )
    return out


def _h2h(db: Session, match: Match) -> list[dict[str, Any]]:
    pair = or_(
        (Match.home_team_id == match.home_team_id) & (Match.away_team_id == match.away_team_id),
        (Match.home_team_id == match.away_team_id) & (Match.away_team_id == match.home_team_id),
    )
    query = (
        select(Match)
        .where(pair, Match.status == "finished", Match.home_yellow.is_not(None), Match.kickoff_utc < match.kickoff_utc)
        .order_by(Match.kickoff_utc.desc())
        .limit(H2H_GAMES)
    )
    return [
        {
            "date": as_utc(m.kickoff_utc).date().isoformat(),
            "home": m.home_team_id == match.home_team_id,
            "score": f"{m.home_goals}-{m.away_goals}",
            "total": cards.card_points(m.home_yellow or 0, m.home_red or 0)
            + cards.card_points(m.away_yellow or 0, m.away_red or 0),
        }
        for m in db.scalars(query)
    ]


def _avg(values: Sequence[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def team_stats(db: Session, team_id: int, before: datetime, season: str) -> dict[str, Any]:
    """Médias do time: últimos 20 jogos (qualquer competição do banco) e a temporada do jogo."""
    query = (
        select(Match)
        .where(
            or_(Match.home_team_id == team_id, Match.away_team_id == team_id),
            Match.status == "finished",
            Match.home_yellow.is_not(None),
            Match.away_yellow.is_not(None),
            Match.kickoff_utc < before,
        )
        .order_by(Match.kickoff_utc.desc())
        .limit(60)
    )
    games = list(db.scalars(query))

    def summary(ms: list[Match]) -> dict[str, Any]:
        mine, theirs, fouls_for, fouls_against = [], [], [], []
        for m in ms:
            is_home = m.home_team_id == team_id
            h = cards.card_points(m.home_yellow or 0, m.home_red or 0)
            a = cards.card_points(m.away_yellow or 0, m.away_red or 0)
            mine.append(h if is_home else a)
            theirs.append(a if is_home else h)
            if m.home_fouls is not None and m.away_fouls is not None:
                fouls_for.append(m.home_fouls if is_home else m.away_fouls)
                fouls_against.append(m.away_fouls if is_home else m.home_fouls)
        return {
            "games": len(ms),
            "cards": _avg(mine),
            "opponent_cards": _avg(theirs),
            "total": _avg([x + y for x, y in zip(mine, theirs, strict=True)]),
            "fouls": _avg(fouls_for),
            "fouls_drawn": _avg(fouls_against),
        }

    return {"last20": summary(games[:SERIES_GAMES]), "season": summary([m for m in games if m.season == season])}


def referee_stats(db: Session, match: Match, name: str | None, league_mean: float) -> dict[str, Any] | None:
    """Histórico do árbitro (nomes unificados como no modelo) nas ligas do mesmo país, antes do jogo."""
    if not name:
        return None
    league = ALL_LEAGUES.get(match.league) or LIVE_ONLY_LEAGUES.get(match.league)
    codes = [c for c, lg in ALL_LEAGUES.items() if league and lg.country == league.country] or [match.league]
    names = cards.RefereeNames()
    rows = list(
        db.scalars(
            select(Match)
            .where(
                Match.league.in_(codes),
                Match.referee.is_not(None),
                Match.status == "finished",
                Match.home_yellow.is_not(None),
                Match.away_yellow.is_not(None),
                Match.kickoff_utc < match.kickoff_utc,
            )
            .order_by(Match.kickoff_utc)
        )
    )
    for m in rows:
        names.add("país", names.key("país", m.referee or ""))
    key = names.key("país", name)
    mine = [m for m in rows if names.key("país", m.referee or "") == key]
    totals = [
        cards.card_points(m.home_yellow or 0, m.home_red or 0) + cards.card_points(m.away_yellow or 0, m.away_red or 0)
        for m in mine
    ]
    teams = {
        t.id: t.name
        for t in db.scalars(
            select(Team).where(Team.id.in_({m.home_team_id for m in mine[-10:]} | {m.away_team_id for m in mine[-10:]}))
        )
    }
    return {
        "name": name,
        "games": len(mine),
        "avg": _avg([float(t) for t in totals]),
        "league_mean": round(league_mean, 2),
        "season_games": sum(1 for m in mine if m.season == match.season),
        "last": [
            {
                "date": as_utc(m.kickoff_utc).date().isoformat(),
                "home": teams.get(m.home_team_id, ""),
                "away": teams.get(m.away_team_id, ""),
                "total": t,
            }
            for m, t in list(zip(mine, totals, strict=True))[-10:][::-1]
        ],
    }


def value_line(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """A linha com a maior diferença modelo − casa (com preço); `value` diz se passa da folga e da faixa de odds."""
    priced = [r for r in rows if r["edge"] is not None]
    return max(priced, key=lambda r: r["edge"]) if priced else None


def _league_name(code: str) -> str:
    league = ALL_LEAGUES.get(code) or LIVE_ONLY_LEAGUES.get(code)
    return league.name if league else code


def upcoming(db: Session, now: datetime) -> list[dict[str, Any]]:
    """Jogos com projeção, do mais próximo ao mais distante, com a linha da casa mais equilibrada."""
    home, away = aliased(Team), aliased(Team)
    query = (
        select(CardProjection, Match, home.name, away.name)
        .join(Match, Match.id == CardProjection.match_id)
        .join(home, home.id == Match.home_team_id)
        .join(away, away.id == Match.away_team_id)
        .where(Match.kickoff_utc >= now - timedelta(hours=2), Match.status != "finished")
        .order_by(Match.kickoff_utc)
    )
    out = []
    for proj, match, home_name, away_name in db.execute(query):
        books = _book_lines(db, match.id)
        ref = _reference_book(books)
        rows = ladder(proj.lam, proj.alpha, books.get(ref) if ref else None)
        priced = [r for r in rows if r["fair"] is not None]
        main = min(priced, key=lambda r: abs(r["fair"] - 0.5)) if priced else None
        out.append(
            {
                "match_id": match.id,
                "kickoff": as_utc(match.kickoff_utc).isoformat(),
                "league": match.league,
                "league_name": _league_name(match.league),
                "home": home_name,
                "away": away_name,
                "projection": round(proj.lam, 2),
                "league_mean": round(proj.league_mean, 2),
                "referee": proj.referee,
                "book": ref,
                "main_line": main,
                "value_line": value_line(rows),
                "value_lines": sum(1 for r in rows if r["value"]),
            }
        )
    return out


def view(db: Session, match_id: int) -> dict[str, Any] | None:
    match = db.get(Match, match_id)
    proj = db.get(CardProjection, match_id)
    if match is None or proj is None:
        return None
    home, away = db.get(Team, match.home_team_id), db.get(Team, match.away_team_id)
    if home is None or away is None:
        return None
    books = _book_lines(db, match.id)
    ref = _reference_book(books)
    rows = ladder(proj.lam, proj.alpha, books.get(ref) if ref else None)
    referee = proj.referee or match.referee
    return {
        "match_id": match.id,
        "kickoff": as_utc(match.kickoff_utc).isoformat(),
        "league": match.league,
        "league_name": _league_name(match.league),
        "season": match.season,
        "status": match.status,
        "home": {"id": home.id, "name": home.name, "api_id": home.api_football_id},
        "away": {"id": away.id, "name": away.name, "api_id": away.api_football_id},
        "referee": referee,
        "projection": {
            "lam": round(proj.lam, 3),
            "alpha": round(proj.alpha, 4),
            "league_mean": round(proj.league_mean, 3),
            "computed_at": as_utc(proj.computed_at).isoformat(),
        },
        "factors": factors(proj, home.name, away.name),
        "series": {
            "home": _team_series(db, home.id, match.kickoff_utc),
            "away": _team_series(db, away.id, match.kickoff_utc),
            "h2h": _h2h(db, match),
        },
        "book": ref,
        "books": sorted(books),
        "ladder": rows,
        "value_line": value_line(rows),
        "referee_stats": referee_stats(db, match, referee, proj.league_mean),
        "team_stats": {
            "home": team_stats(db, home.id, match.kickoff_utc, match.season),
            "away": team_stats(db, away.id, match.kickoff_utc, match.season),
        },
    }
