"""Odds atuais (fotos) da The Odds API, plano grátis: 500 créditos por mês.

Cada coleta pede uma liga, a região `eu` e três mercados (1X2, mais/menos e handicap asiático): custa 3 créditos
(mercados × regiões; liga sem jogos abertos não custa nada). O sistema guarda o saldo informado pela fonte em cada
resposta e recusa coletar quando o saldo chega à reserva, para nunca ficar sem odds no fim do mês.

Cada foto é resumida em três "casas":
- `pinnacle`: a casa afiada, referência de preço justo;
- `betfair_exchange`: a bolsa de apostas (só 1X2 nesta fonte);
- `market_avg`: a média das casas comuns (sem as bolsas), com pelo menos 3 casas na mesma linha. É o preço de
  registro das apostas no papel, o mesmo do Avaliador: um preço que qualquer apostador conseguiria.

Mercados com soma de probabilidades impossível são descartados (`plausible_market`), como no histórico.
"""

import difflib
import urllib.parse
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.models import Match, OddsSnapshot, OddsSnapshotRun, Team, TeamAlias, as_utc
from intellisports.services.http import HttpNetworkError, HttpResponse, get_json
from intellisports.services.leagues import League
from intellisports.services.odds_math import plausible_market
from intellisports.services.team_matching import normalize_name

SOURCE = "the_odds_api"
BASE_URL = "https://api.the-odds-api.com/v4"
REGIONS = "eu"
API_MARKETS = {"h2h": "1x2", "totals": "ou", "spreads": "ah"}
CREDITS_PER_CALL = len(API_MARKETS)  # mercados × regiões
CREDIT_RESERVE = 50  # nunca gastar os últimos 50 créditos do mês
MIN_INTERVAL_PER_LEAGUE = timedelta(minutes=10)
MIN_BOOKS_FOR_AVERAGE = 3
# Bolsas (preço entre apostadores) não entram na média das casas.
EXCHANGE_KEYS = frozenset({"betfair_ex_eu", "betfair_ex_uk", "betfair_ex_au", "matchbook", "smarkets"})
REFERENCE_KEYS = {"pinnacle": "pinnacle", "betfair_ex_eu": "betfair_exchange"}
LINK_WINDOW = timedelta(hours=3)
LINK_MIN_SIMILARITY = 0.6
LINK_MARGIN = 0.15

Book = dict[tuple[str, float], dict[str, float]]  # (mercado, linha) -> {seleção: odd}


class TheOddsApiError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class OddsEvent:
    id: str
    kickoff_utc: datetime
    home: str
    away: str
    books: dict[str, Book] = field(default_factory=dict)  # casa -> mercados


@dataclass(frozen=True)
class SummaryQuote:
    bookmaker: str
    market: str
    line: float
    selection: str
    price: float
    books: int


@dataclass(frozen=True)
class SnapshotSummary:
    league: str
    events: int
    linked: int
    quotes: int
    unmatched: list[str]
    credits_used: int | None
    credits_remaining: int | None


def _parse_time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return as_utc(datetime.fromisoformat(value.replace("Z", "+00:00")))
    except ValueError:
        return None


def _price(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) and value > 1.0 else None


def _point(value: object) -> float | None:
    if not isinstance(value, int | float):
        return None
    quarters = round(float(value) * 4)
    return quarters / 4 if abs(float(value) * 4 - quarters) < 1e-9 else None


def _market(key: str, outcomes: list[dict[str, object]], home: str, away: str) -> tuple[float, dict[str, float]] | None:
    """Converte um mercado da fonte para a convenção do banco: (linha, {seleção: odd})."""
    prices: dict[str, float] = {}
    if key == "h2h":
        names = {home: "home", away: "away", "Draw": "draw"}
        for outcome in outcomes:
            selection, price = names.get(str(outcome.get("name"))), _price(outcome.get("price"))
            if selection and price:
                prices[selection] = price
        return (0.0, prices) if set(prices) == {"home", "draw", "away"} else None
    if key == "totals":
        points = set()
        for outcome in outcomes:
            selection = {"Over": "over", "Under": "under"}.get(str(outcome.get("name")))
            price, point = _price(outcome.get("price")), _point(outcome.get("point"))
            if selection and price and point is not None:
                prices[selection] = price
                points.add(point)
        return (points.pop(), prices) if set(prices) == {"over", "under"} and len(points) == 1 else None
    # spreads: cada time traz o próprio handicap; a linha do banco é o handicap do mandante.
    points_by_side: dict[str, float] = {}
    for outcome in outcomes:
        name = str(outcome.get("name"))
        side = "home" if name == home else "away" if name == away else None
        price, point = _price(outcome.get("price")), _point(outcome.get("point"))
        if side and price and point is not None:
            prices[side] = price
            points_by_side[side] = point
    if set(prices) != {"home", "away"} or abs(points_by_side["home"] + points_by_side["away"]) > 1e-9:
        return None
    return points_by_side["home"], prices


def parse_events(body: object) -> list[OddsEvent]:
    if not isinstance(body, list):
        raise TheOddsApiError("unexpected_response")
    events = []
    for item in body:
        if not isinstance(item, dict):
            continue
        kickoff = _parse_time(item.get("commence_time"))
        home, away = item.get("home_team"), item.get("away_team")
        if kickoff is None or not isinstance(home, str) or not isinstance(away, str):
            continue
        books: dict[str, Book] = {}
        for bookmaker in item.get("bookmakers") or []:
            if not isinstance(bookmaker, dict) or not isinstance(bookmaker.get("key"), str):
                continue
            book: Book = {}
            for market in bookmaker.get("markets") or []:
                if not isinstance(market, dict) or market.get("key") not in API_MARKETS:
                    continue
                outcomes = [o for o in market.get("outcomes") or [] if isinstance(o, dict)]
                parsed = _market(str(market["key"]), outcomes, home, away)
                if parsed is not None:
                    line, prices = parsed
                    book[(API_MARKETS[str(market["key"])], line)] = prices
            if book:
                books[bookmaker["key"]] = book
        events.append(OddsEvent(str(item.get("id", "")), kickoff, home, away, books))
    return events


def summarize(event: OddsEvent) -> list[SummaryQuote]:
    """Pinnacle, Betfair Exchange e a média das casas comuns, por mercado e linha. Só mercados plausíveis."""
    quotes: list[SummaryQuote] = []
    for key, name in REFERENCE_KEYS.items():
        for (market, line), prices in event.books.get(key, {}).items():
            if plausible_market(name, list(prices.values())):
                quotes.extend(SummaryQuote(name, market, line, s, p, 1) for s, p in prices.items())
    pooled: dict[tuple[str, float], list[dict[str, float]]] = defaultdict(list)
    for key, book in event.books.items():
        if key in EXCHANGE_KEYS:
            continue
        for (market, line), prices in book.items():
            if plausible_market(key, list(prices.values())):
                pooled[(market, line)].append(prices)
    for (market, line), books in pooled.items():
        if len(books) < MIN_BOOKS_FOR_AVERAGE:
            continue
        average = {s: sum(b[s] for b in books) / len(books) for s in books[0]}
        if plausible_market("market_avg", list(average.values())):
            quotes.extend(
                SummaryQuote("market_avg", market, line, s, round(p, 4), len(books)) for s, p in average.items()
            )
    return quotes


def _similarity(name: str, candidates: Iterable[str]) -> float:
    target = normalize_name(name)
    return max((difflib.SequenceMatcher(None, target, normalize_name(c)).ratio() for c in candidates), default=0.0)


def link_events(db: Session, league: League, events: list[OddsEvent]) -> tuple[dict[str, int], list[str]]:
    """Pareia cada evento da fonte com um jogo do calendário (mesma liga, horário próximo, nomes parecidos).

    Apelido já conhecido decide sozinho. Sem apelido, entre os jogos do mesmo horário, vence o de nomes mais
    parecidos (comparando com o nome canônico e com os nomes das outras fontes), com folga sobre o segundo. Os pares
    aceitos viram apelidos gravados (sem commit).
    """
    if not events:
        return {}, []
    start = min(e.kickoff_utc for e in events) - LINK_WINDOW
    end = max(e.kickoff_utc for e in events) + LINK_WINDOW
    matches = list(
        db.scalars(
            select(Match).where(
                Match.league == league.id,
                Match.kickoff_utc >= start,
                Match.kickoff_utc <= end,
                Match.status.not_in(("cancelled", "finished")),
            )
        )
    )
    aliases = {
        a.alias: a.team_id
        for a in db.scalars(select(TeamAlias).where(TeamAlias.source == SOURCE, TeamAlias.country == league.country))
    }
    names: dict[int, set[str]] = defaultdict(set)
    for team in db.scalars(select(Team).where(Team.country == league.country)):
        names[team.id].add(team.name)
    for alias in db.scalars(select(TeamAlias).where(TeamAlias.country == league.country)):
        names[alias.team_id].add(alias.alias)

    linked: dict[str, int] = {}
    unmatched: list[str] = []
    for event in events:
        nearby = [m for m in matches if abs(as_utc(m.kickoff_utc) - event.kickoff_utc) <= LINK_WINDOW]
        home_id, away_id = aliases.get(event.home), aliases.get(event.away)
        compatible = [
            m
            for m in nearby
            if (home_id is None or m.home_team_id == home_id) and (away_id is None or m.away_team_id == away_id)
        ]
        scored = sorted(
            (
                (
                    (
                        (1.0 if home_id else _similarity(event.home, names[m.home_team_id]))
                        + (1.0 if away_id else _similarity(event.away, names[m.away_team_id]))
                    )
                    / 2,
                    m.id,
                    m,
                )
                for m in compatible
            ),
            key=lambda item: (item[0], -item[1]),
            reverse=True,
        )
        if not scored:
            unmatched.append(f"{event.home} × {event.away}")
            continue
        best, _, match = scored[0]
        second = scored[1][0] if len(scored) > 1 else 0.0
        if best < LINK_MIN_SIMILARITY or best - second < LINK_MARGIN:
            unmatched.append(f"{event.home} × {event.away}")
            continue
        linked[event.id] = match.id
        for name, team_id in ((event.home, match.home_team_id), (event.away, match.away_team_id)):
            if name not in aliases:
                db.add(TeamAlias(source=SOURCE, country=league.country, alias=name, team_id=team_id))
                aliases[name] = team_id
    return linked, unmatched


def last_run(db: Session, league: str | None = None) -> OddsSnapshotRun | None:
    query = select(OddsSnapshotRun).order_by(OddsSnapshotRun.captured_at.desc()).limit(1)
    if league is not None:
        query = query.where(OddsSnapshotRun.league == league)
    return db.scalar(query)


def credits_remaining(db: Session) -> int | None:
    """Último saldo informado pela fonte (None se nunca coletou ou a fonte não informou)."""
    run = db.scalar(
        select(OddsSnapshotRun)
        .where(OddsSnapshotRun.credits_remaining.is_not(None))
        .order_by(OddsSnapshotRun.captured_at.desc())
        .limit(1)
    )
    return run.credits_remaining if run else None


def check_budget(db: Session, league: League, now: datetime) -> None:
    remaining = credits_remaining(db)
    if remaining is not None and remaining - CREDITS_PER_CALL < CREDIT_RESERVE:
        raise TheOddsApiError("reserve_reached")
    previous = last_run(db, league.id)
    if previous is not None and now - as_utc(previous.captured_at) < MIN_INTERVAL_PER_LEAGUE:
        raise TheOddsApiError("too_soon")


def fetch_odds(league: League, api_key: str, fetch: Callable[..., HttpResponse] = get_json) -> HttpResponse:
    query = urllib.parse.urlencode(
        {
            "apiKey": api_key,
            "regions": REGIONS,
            "markets": ",".join(API_MARKETS),
            "oddsFormat": "decimal",
            "dateFormat": "iso",
        }
    )
    try:
        response = fetch(f"{BASE_URL}/sports/{league.the_odds_api}/odds?{query}")
    except HttpNetworkError:
        raise TheOddsApiError("network") from None
    if response.status == 401:
        raise TheOddsApiError("invalid_key")
    if response.status == 429:
        raise TheOddsApiError("quota_exhausted" if "quota" in str(response.body).lower() else "rate_limited")
    if response.status != 200:
        raise TheOddsApiError("unknown")
    return response


def _header_int(headers: dict[str, str], name: str) -> int | None:
    try:
        return int(float(headers[name]))
    except (KeyError, ValueError):
        return None


def snapshot_league(
    db: Session, league: League, api_key: str, now: datetime, fetch: Callable[..., HttpResponse] = get_json
) -> SnapshotSummary:
    """Coleta, resume e grava a foto de odds dos jogos ainda não iniciados de uma liga. Faz commit."""
    if not league.the_odds_api:
        raise TheOddsApiError("unsupported_league")
    check_budget(db, league, now)
    response = fetch_odds(league, api_key, fetch)
    events = [e for e in parse_events(response.body) if e.kickoff_utc > now]
    linked, unmatched = link_events(db, league, events)
    run = OddsSnapshotRun(
        captured_at=now,
        league=league.id,
        events=len(events),
        linked=len(linked),
        unmatched=unmatched,
        credits_used=_header_int(response.headers, "x-requests-last"),
        credits_remaining=_header_int(response.headers, "x-requests-remaining"),
    )
    db.add(run)
    db.flush()
    quotes = 0
    for event in events:
        match_id = linked.get(event.id)
        if match_id is None:
            continue
        for q in summarize(event):
            db.add(
                OddsSnapshot(
                    run_id=run.id,
                    captured_at=now,
                    match_id=match_id,
                    bookmaker=q.bookmaker,
                    market=q.market,
                    line=q.line,
                    selection=q.selection,
                    price=q.price,
                    books=q.books,
                )
            )
            quotes += 1
    db.commit()
    return SnapshotSummary(
        league.id, len(events), len(linked), quotes, unmatched, run.credits_used, run.credits_remaining
    )


def latest_book(db: Session, match_id: int) -> tuple[datetime, dict[tuple[str, str, float], dict[str, float]]] | None:
    """A foto mais recente de um jogo: (horário, {(casa, mercado, linha): {seleção: odd}})."""
    latest = db.scalar(
        select(OddsSnapshot.captured_at)
        .where(OddsSnapshot.match_id == match_id)
        .order_by(OddsSnapshot.captured_at.desc())
        .limit(1)
    )
    if latest is None:
        return None
    book: dict[tuple[str, str, float], dict[str, float]] = {}
    for q in db.scalars(
        select(OddsSnapshot).where(OddsSnapshot.match_id == match_id, OddsSnapshot.captured_at == latest)
    ):
        book.setdefault((q.bookmaker, q.market, float(q.line)), {})[q.selection] = float(q.price)
    return as_utc(latest), book
