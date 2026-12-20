"""Jogos de hoje e entradas de agora: as duas visões centrais do Início e de Entradas.

- **Dia de futebol:** das 06:00 de um dia às 05:59 do seguinte, em Brasília, para a rodada da noite (e a da madrugada
  na Europa/América) não sumir na virada da meia-noite.
- **Jogos de hoje:** todos os jogos do dia de todas as competições acompanhadas (as ligas do calendário e as copas do
  ao vivo), cada um com placar, minuto e o que temos dele (entradas e o estado de cada uma, múltipla).
- **Agora:** jogos rolando, os das próximas 12 horas e os encerrados nas últimas 3 horas, com as entradas de cada um.

**Leitura do jogo (30/11/2026, redesenho da Hoje):** a chance de cada resultado pelo mercado sem a margem (Pinnacle;
sem ela, a média das casas) na foto de odds mais recente antes do apito; com a bola rolando, a do modelo ao vivo v2
(placar, minuto, expulsões); no fim, quanto o mercado dava para o resultado que saiu. Só probabilidades: nada de odd de
casa nem de "oportunidade" na tela Hoje. Competição com país e ordem para agrupar.

Ordem única (a mesma em todas as listas): ao vivo primeiro (pelo minuto), depois os próximos pelo horário do apito, e os
encerrados por último (os mais recentes primeiro). Dentro do jogo, as entradas por família de mercado.
"""

import uuid
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.domain.markets import FAMILIES
from intellisports.models import LiveEvent, LiveSnapshot, Match, MultipleEntry, PrematchOdds, Team, as_utc
from intellisports.services import entries, live_model, odds_math
from intellisports.services.leagues import ALL_LEAGUES, LIVE_ONLY_LEAGUES

BRASILIA = ZoneInfo("America/Sao_Paulo")
DAY_STARTS = time(6, 0)
NEXT_HOURS = timedelta(hours=12)
RECENT_HOURS = timedelta(hours=3)
FAMILY_ORDER = {key: i for i, key in enumerate(FAMILIES)}
COUNTRY_PT = {
    "England": "Inglaterra", "Italy": "Itália", "Spain": "Espanha", "Germany": "Alemanha", "Brazil": "Brasil",
    "France": "França", "Portugal": "Portugal", "Netherlands": "Holanda", "World": "Internacional",
    "Europe": "Europa", "South America": "América do Sul", "Scotland": "Escócia", "Turkey": "Turquia",
    "Belgium": "Bélgica", "Greece": "Grécia", "Austria": "Áustria",
    "Switzerland": "Suíça", "Denmark": "Dinamarca", "Poland": "Polônia",
    "Saudi-Arabia": "Arábia Saudita", "Japan": "Japão", "Australia": "Austrália", "Mexico": "México",
    "USA": "Estados Unidos", "Argentina": "Argentina", "Colombia": "Colômbia", "Peru": "Peru", "Chile": "Chile",
}  # fmt: skip
# Ordem de exibição dos grupos: as 5 ligas do estudo, depois as copas e o resto (ordem alfabética).
LEAGUE_ORDER = {
    key: i for i, key in enumerate(("BRASILEIRAO", "EPL", "SERIE_A", "LA_LIGA", "BUNDESLIGA", "UCL", "UEL"))
}
PRICE_SOURCES = ("api_football", "api_football_early")  # foto de 1 h antes; sem ela, a antecipada


def football_day(now: datetime) -> tuple[datetime, datetime]:
    """Início e fim (UTC) do dia de futebol que contém `now`."""
    local = now.astimezone(BRASILIA)
    day = local.date() if local.time() >= DAY_STARTS else local.date() - timedelta(days=1)
    start = datetime.combine(day, DAY_STARTS, BRASILIA).astimezone(UTC)
    return start, start + timedelta(days=1)


def _last_snapshot(db: Session, match_id: int) -> LiveSnapshot | None:
    return db.scalars(
        select(LiveSnapshot)
        .where(LiveSnapshot.match_id == match_id, LiveSnapshot.source == "api_football")
        .order_by(LiveSnapshot.captured_at.desc())
        .limit(1)
    ).first()


STALE = timedelta(minutes=20)
SURELY_OVER = timedelta(hours=2, minutes=30)


def _state(db: Session, match: Match, now: datetime) -> dict[str, Any]:
    """Situação do jogo pela última foto do ao vivo (o calendário das ligas atualiza de hora em hora). Foto parada há
    mais de 20 min com o apito há mais de 2 h 30 conta como encerrado (o coletor às vezes perde a foto final)."""
    snap = _last_snapshot(db, match.id)
    status = match.status
    minute = None
    home_goals, away_goals = match.home_goals, match.away_goals
    if snap is not None:
        stale = now - as_utc(snap.captured_at) > STALE and now - as_utc(match.kickoff_utc) > SURELY_OVER
        if snap.status in ("FT", "AET", "PEN") or match.status == "finished" or stale:
            status = "finished"
        elif snap.status in ("1H", "2H", "HT", "ET", "BT", "P", "LIVE", "INT", "SUSP"):
            status = "live"
            minute = snap.minute
        if snap.home_goals is not None:
            home_goals, away_goals = snap.home_goals, snap.away_goals
    return {
        "status": status,
        "period": snap.status if snap is not None else None,
        "minute": minute,
        "home_goals": home_goals,
        "away_goals": away_goals,
    }


def _market_1x2(db: Session, match: Match) -> dict[str, Any] | None:
    """Chance de cada resultado pelo mercado sem a margem, na foto mais recente antes do apito."""
    for source in PRICE_SOURCES:
        row = db.get(PrematchOdds, (match.id, source))
        if row is None or not row.books or as_utc(row.captured_at) > as_utc(match.kickoff_utc):
            continue
        for book in ("pinnacle", "market_avg"):
            quote = (row.prices.get(book) or {}).get("1x2") or {}
            if {"home", "draw", "away"} <= set(quote):
                fair = odds_math.fair_probabilities([quote["home"], quote["draw"], quote["away"]])
                return {
                    "home": round(fair[0], 3), "draw": round(fair[1], 3), "away": round(fair[2], 3),
                    "book": "Pinnacle" if book == "pinnacle" else "média das casas",
                    "captured_at": as_utc(row.captured_at).isoformat(),
                }  # fmt: skip
    return None


def _insight(db: Session, match: Match, state: dict[str, Any]) -> dict[str, Any]:
    """Mercado antes do jogo, modelo ao vivo v2 durante e, no fim, a chance que o mercado dava ao resultado."""
    market = _market_1x2(db, match)
    out: dict[str, Any] = {"market": market, "live": None, "result_prob": None}
    hg, ag = state["home_goals"], state["away_goals"]
    if state["status"] == "finished" and market and hg is not None and ag is not None:
        result = "home" if hg > ag else ("away" if ag > hg else "draw")
        out["result"], out["result_prob"] = result, market[result]
    if state["status"] == "live" and market and hg is not None and ag is not None:
        snap = _last_snapshot(db, match.id)
        if snap is not None:
            from intellisports.services import live  # tardia: o ao vivo importa este módulo

            lambdas, _ = live.prematch_lambdas(db, match)
            reds = db.scalars(
                select(LiveEvent.side).where(
                    LiveEvent.match_id == match.id, LiveEvent.type == "Card", LiveEvent.detail.contains("Red")
                )
            ).all()
            probs = live_model.display_probabilities(
                lambdas[0], lambdas[1], snap.status, snap.minute, snap.extra, hg, ag,
                red_home=sum(1 for r in reds if r == "home"), red_away=sum(1 for r in reds if r == "away"),
            )  # fmt: skip
            out["live"] = {"home": round(probs.home, 3), "draw": round(probs.draw, 3), "away": round(probs.away, 3)}
    return out


def _order(game: dict[str, Any]) -> tuple[int, float]:
    kickoff = datetime.fromisoformat(game["kickoff"]).timestamp()
    if game["status"] == "live":
        return 0, -(game["minute"] or 0)
    if game["status"] == "finished":
        return 2, -kickoff
    return 1, kickoff


# A montagem das anotações é a parte lenta da Hoje (~1,5 s): guardada por 60 s por usuário (19/12/2026). A tela
# atualiza a cada minuto; uma entrada nova aparece aqui em até 1 minuto (no Ao vivo, na hora).
LISTING_TTL = timedelta(seconds=60)
_LISTING: dict[Any, tuple[datetime, list[dict[str, Any]]]] = {}


def _cached_entries(db: Session, user_id: uuid.UUID, now: datetime) -> list[dict[str, Any]]:
    cached = _LISTING.get(user_id)
    if cached is not None and timedelta(0) <= now - cached[0] < LISTING_TTL:
        return cached[1]
    every: list[dict[str, Any]] = entries.listing(db, user_id, include_rules=False)["entries"]
    _LISTING[user_id] = (now, every)
    return every


def _games(
    db: Session,
    user_id: uuid.UUID,
    matches: list[Match],
    now: datetime,
    insight: bool = False,
    every: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    ids = {m.id for m in matches}
    # As regras antigas (desligadas em 27/11) ficam de fora: o cálculo delas é lento e não há entradas novas.
    if every is None:
        every = _cached_entries(db, user_id, now)
    listed = [e for e in every if e["match_id"] in ids]
    by_match: dict[int, list[dict[str, Any]]] = {}
    for e in listed:
        by_match.setdefault(e["match_id"], []).append(e)
    in_multiple: set[int] = set()
    for row in db.scalars(select(MultipleEntry).where(MultipleEntry.settled_at.is_(None))):
        in_multiple |= {leg["match_id"] for leg in row.legs or []}
    teams = {
        t.id: t
        for t in db.scalars(
            select(Team).where(Team.id.in_({m.home_team_id for m in matches} | {m.away_team_id for m in matches}))
        )
    }
    out = []
    for m in matches:
        league = ALL_LEAGUES.get(m.league) or LIVE_ONLY_LEAGUES.get(m.league)
        home, away = teams.get(m.home_team_id), teams.get(m.away_team_id)
        mine = sorted(by_match.get(m.id, []), key=lambda e: (FAMILY_ORDER.get(e["family"] or "", 9), e["id"]))
        state = _state(db, m, now)
        out.append(
            {
                "match_id": m.id,
                "league": m.league,
                "league_name": league.name if league else m.league,
                "league_country": COUNTRY_PT.get(league.country, league.country) if league else "",
                "league_order": LEAGUE_ORDER.get(m.league, 50),
                **({"insight": _insight(db, m, state)} if insight else {}),
                "kickoff": as_utc(m.kickoff_utc).isoformat(),
                "home": home.name if home else "",
                "away": away.name if away else "",
                "home_api_id": home.api_football_id if home else None,
                "away_api_id": away.api_football_id if away else None,
                "neutral": m.neutral,
                **state,
                "entries": mine,
                "entry_counts": {
                    state: sum(1 for e in mine if e["status"] == state) for state in ("pending", "settled", "void")
                },
                "in_multiple": m.id in in_multiple,
            }
        )
    out.sort(key=_order)
    return out


def today(db: Session, user_id: uuid.UUID, now: datetime, every: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    start, end = football_day(now)
    matches = list(
        db.scalars(
            select(Match).where(
                Match.kickoff_utc >= start,
                Match.kickoff_utc < end,
                Match.status.not_in(("cancelled", "postponed")),
            )
        )
    )
    games = _games(db, user_id, matches, now, insight=True, every=every)
    return {
        "day_start": start.isoformat(),
        "day_end": end.isoformat(),
        "games": games,
        "counts": {s: sum(1 for g in games if g["status"] == s) for s in ("live", "scheduled", "finished")},
    }


def now_view(db: Session, user_id: uuid.UUID, now: datetime) -> dict[str, Any]:
    """Jogos rolando, das próximas 12 h e encerrados nas últimas 3 h que têm entradas, com as entradas de cada um."""
    matches = list(
        db.scalars(
            select(Match).where(
                Match.kickoff_utc >= now - RECENT_HOURS - timedelta(hours=2),
                Match.kickoff_utc <= now + NEXT_HOURS,
                Match.status.not_in(("cancelled", "postponed")),
            )
        )
    )
    games = []
    for g in _games(db, user_id, matches, now):
        if not g["entries"]:
            continue
        if g["status"] == "finished":
            snap = _last_snapshot(db, g["match_id"])
            ended = as_utc(snap.captured_at) if snap is not None else datetime.fromisoformat(g["kickoff"])
            if now - ended > RECENT_HOURS:
                continue
        games.append(g)
    flat = [e for g in games for e in g["entries"]]
    return {
        "games": games,
        "counts": {
            "pre_waiting": sum(1 for g in games if g["status"] == "scheduled" for _ in g["entries"]),
            "live": sum(1 for g in games if g["status"] == "live" for _ in g["entries"]),
            "finished_recent": sum(1 for g in games if g["status"] == "finished" for _ in g["entries"]),
            "entries": len(flat),
        },
    }
