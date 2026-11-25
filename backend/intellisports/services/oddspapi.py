"""Histórico de odds da Pinnacle desde 13/01/2026 pela OddsPapi (plano grátis), para cobrir o buraco do
football-data.co.uk, que perdeu a Pinnacle em janeiro de 2026.

O que foi confirmado na API em 22/11/2026 (docs/fase-2-dados.md):
- Cota grátis: 250 requisições por mês. `/v4/account` não gasta cota; `/v4/historical-odds` também não, mas
  é recusado quando a cota acaba. Por isso o código guarda uma reserva.
- `/v4/historical-odds` só atende jogos encerrados, exige 5 s entre chamadas e devolve a série completa de
  mudanças de preço (`createdAt`, `price`), em ordem cronológica, inclusive depois do apito (ao vivo).
- O histórico começa em 13/01/2026. Jogos anteriores devolvem 404.
- A casa `pinnacle` funciona no histórico do plano grátis. `pinnacle+30` traz os mesmos preços 30 s depois.
- Mercados: 1X2 = 101 (101 casa, 102 empate, 103 fora); mais/menos 2,5 = 1010 (1010 mais, 1011 menos);
  handicap asiático = um mercado por linha, com o handicap do mandante (o mesmo sinal do football-data.co.uk).

Odd de fechamento: o último preço antes do **horário marcado**, desde que ele tenha mudado na última hora antes do
jogo. Dois cuidados, vistos nos dados:
- A Pinnacle troca para o mercado ao vivo no horário marcado, mesmo que o apito real atrase: em Liverpool × Burnley
  (17/01/2026), às 15:00:08 a margem do 1X2 saltou de 3,7% para 7,2% e o limite caiu de ~85 mil para ~17 mil, com
  o apito real às 15:01:08. Usar o apito real como corte pegaria preço ao vivo.
- Há jogos em que a coleta da fonte parou dias antes (o último preço era de uma semana antes). Esse preço não é
  fechamento e fica de fora.
A série completa fica guardada em disco para derivar outros momentos depois.
"""

import gzip
import hashlib
import json
import time
import urllib.parse
from collections import defaultdict
from collections.abc import Callable, Hashable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from intellisports.models import DataImport, Match, OddsQuote
from intellisports.services.http import HttpNetworkError, HttpResponse, get_json
from intellisports.services.leagues import League, europe_season_label
from intellisports.services.odds_math import plausible_market
from intellisports.services.team_matching import SourceGame, as_utc, known_matches, resolve_teams

SOURCE = "oddspapi"
BASE_URL = "https://api.oddspapi.io/v4"
SOCCER = 10
TOURNAMENTS = {"EPL": 17, "SERIE_A": 23, "LA_LIGA": 8, "BUNDESLIGA": 35, "BRASILEIRAO": 325}
BOOKMAKER = "pinnacle"
HISTORY_START = datetime(2026, 1, 13, tzinfo=UTC)

MARKET_1X2 = "101"
OUTCOMES_1X2 = {"101": "home", "102": "draw", "103": "away"}
MARKET_OU25 = "1010"
OUTCOMES_OU = {"1010": "over", "1011": "under"}

# O preço de fechamento precisa ter mudado nesta janela antes do apito; senão a coleta parou antes.
CLOSING_MAX_STALENESS = timedelta(minutes=60)
SECONDS_BETWEEN_HISTORY_CALLS = 5.5
SECONDS_BETWEEN_OTHER_CALLS = 2.5
# Requisições pagas que nunca são usadas por este importador: sobram para testes e para o próximo mês.
QUOTA_RESERVE = 50
# Pareamento por horário: jogos da fonte e do banco que começam com até 15 min de diferença.
VOTE_WINDOW = timedelta(minutes=15)
MATCH_WINDOW = timedelta(hours=36)


class OddsPapiError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code
        self.retry_seconds = 10.0


@dataclass(frozen=True)
class PapiFixture:
    id: str
    # Horário marcado: pareamento com as outras fontes e limite do fechamento (a Pinnacle abre o mercado ao vivo
    # no horário marcado, mesmo que o apito real atrase).
    scheduled_utc: datetime
    kickoff_utc: datetime  # apito real, quando a fonte informa (só informativo)
    status: int | None
    home_id: int
    home: str
    away_id: int
    away: str


@dataclass(frozen=True)
class AhLine:
    handicap: float
    home_outcome: str
    away_outcome: str


@dataclass(frozen=True)
class ClosingQuote:
    market: str
    line: float
    selection: str
    price: float


@dataclass
class ImportSummary:
    league: str
    fixtures: int = 0
    linked: int = 0
    downloaded: int = 0
    cached: int = 0
    without_history: int = 0
    with_closing: dict[str, int] = field(default_factory=lambda: {"1x2": 0, "ou": 0, "ah": 0})
    unmatched_teams: list[str] = field(default_factory=list)
    unlinked_fixtures: int = 0


# --- chamadas -------------------------------------------------------------------------------------------------------


def _url(path: str, api_key: str, **params: str | int) -> str:
    return f"{BASE_URL}/{path}?" + urllib.parse.urlencode({**params, "apiKey": api_key})


def _error_code(response: HttpResponse) -> str:
    error = response.body.get("error") if isinstance(response.body, dict) else None
    code = str(error.get("code")) if isinstance(error, dict) else ""
    if response.status == 404:
        return "not_found"
    if response.status == 401:
        return "invalid_key"
    if response.status == 429:
        return "quota_exhausted" if code == "REQUEST_LIMIT_EXCEEDED" else "rate_limited"
    if response.status == 403:
        return "restricted"
    return "unknown"


def _retry_seconds(response: HttpResponse) -> float:
    error = response.body.get("error") if isinstance(response.body, dict) else None
    retry_ms = error.get("retryMs") if isinstance(error, dict) else None
    return min(float(retry_ms) / 1000, 60.0) if isinstance(retry_ms, int | float) and retry_ms > 0 else 10.0


def call(path: str, api_key: str, fetch: Callable[..., HttpResponse] = get_json, **params: str | int) -> Any:
    try:
        response = fetch(_url(path, api_key, **params), timeout=120)
    except HttpNetworkError:
        raise OddsPapiError("network") from None
    if response.status != 200:
        error = OddsPapiError(_error_code(response))
        error.retry_seconds = _retry_seconds(response)
        raise error
    return response.body


HISTORY_ATTEMPTS = 4


def fetch_history(
    api_key: str, fixture_id: str, pause: Callable[[float], None], fetch: Callable[..., HttpResponse] = get_json
) -> Any:
    """Histórico de um jogo. Grátis, então vale tentar de novo quando a fonte pede calma ou a rede falha.
    As chamadas pagas nunca são repetidas: até a recusa por ritmo gasta cota."""
    for attempt in range(HISTORY_ATTEMPTS):
        try:
            return call("historical-odds", api_key, fetch, fixtureId=fixture_id, bookmakers=BOOKMAKER)
        except OddsPapiError as error:
            if error.code not in ("rate_limited", "network") or attempt == HISTORY_ATTEMPTS - 1:
                raise
            pause(error.retry_seconds if error.code == "rate_limited" else 15.0)
    raise OddsPapiError("unknown")  # inalcançável: o laço sempre devolve ou levanta


def quota(api_key: str, fetch: Callable[..., HttpResponse] = get_json) -> tuple[int, int]:
    """(usadas, limite) no mês. Não gasta cota. A resposta traz a própria chave: ela nunca sai daqui."""
    body = call("account", api_key, fetch)
    subscriptions = body.get("subscriptions") if isinstance(body, dict) else None
    if not isinstance(subscriptions, list) or not subscriptions:
        raise OddsPapiError("unexpected_response")
    active = [s for s in subscriptions if isinstance(s, dict) and s.get("is_active")] or subscriptions
    return int(active[0].get("request_count") or 0), int(active[0].get("request_limit") or 0)


def ensure_quota(api_key: str, needed: int, fetch: Callable[..., HttpResponse] = get_json) -> tuple[int, int]:
    used, limit = quota(api_key, fetch)
    if limit - used - needed < QUOTA_RESERVE:
        raise OddsPapiError("quota_reserve")
    return used, limit


# --- leitura --------------------------------------------------------------------------------------------------------


def _ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def parse_fixtures(body: object) -> list[PapiFixture]:
    if not isinstance(body, list):
        raise OddsPapiError("unexpected_response")
    fixtures = []
    for item in body:
        try:
            scheduled = _ts(str(item["startTime"]))
            fixtures.append(
                PapiFixture(
                    id=str(item["fixtureId"]),
                    scheduled_utc=scheduled,
                    kickoff_utc=_ts(str(item["trueStartTime"])) if item.get("trueStartTime") else scheduled,
                    status=item.get("statusId"),
                    home_id=int(item["participant1Id"]),
                    home=str(item["participant1Name"]),
                    away_id=int(item["participant2Id"]),
                    away=str(item["participant2Name"]),
                )
            )
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return fixtures


def ah_lines(markets: object) -> dict[str, AhLine]:
    """Mercados de handicap asiático do jogo todo, a partir da lista `/v4/markets`."""
    lines: dict[str, AhLine] = {}
    if not isinstance(markets, list):
        raise OddsPapiError("unexpected_response")
    for market in markets:
        if not isinstance(market, dict) or market.get("sportId") != SOCCER:
            continue
        if market.get("marketName") != "Asian Handicap" or market.get("period") != "fulltime":
            continue
        names = {str(o["outcomeId"]): o["outcomeName"] for o in market.get("outcomes", [])}
        home = next((oid for oid, name in names.items() if name == "1"), None)
        away = next((oid for oid, name in names.items() if name == "2"), None)
        if home and away:
            lines[str(market["marketId"])] = AhLine(float(market["handicap"]), home, away)
    return lines


def keep_markets(body: dict[str, Any], ah: dict[str, AhLine]) -> dict[str, Any]:
    """Guarda em disco só os mercados usados (1X2, mais/menos 2,5 e handicap asiático): ~10% do tamanho."""
    wanted = {MARKET_1X2, MARKET_OU25, *ah}
    books = {}
    for slug, book in (body.get("bookmakers") or {}).items():
        markets = {mid: m for mid, m in (book.get("markets") or {}).items() if mid in wanted}
        books[slug] = {"markets": markets}
    return {"fixtureId": body.get("fixtureId"), "bookmakers": books}


def _closing_price(entries: list[dict[str, Any]], kickoff: datetime) -> tuple[float, datetime] | None:
    before = [e for e in entries if e.get("price") and _ts(str(e["createdAt"])) < kickoff]
    if not before:
        return None
    last = max(before, key=lambda e: str(e["createdAt"]))
    if last.get("active") is False:
        return None
    price = float(last["price"])
    return (price, _ts(str(last["createdAt"]))) if price > 1.0 else None


def _market_closing(
    market: dict[str, Any] | None, outcomes: dict[str, str], kickoff: datetime
) -> dict[str, float] | None:
    """Fechamento de um mercado completo, com pelo menos uma mudança de preço na última hora antes do apito."""
    if not market:
        return None
    prices: dict[str, float] = {}
    latest: datetime | None = None
    for oid, selection in outcomes.items():
        outcome = (market.get("outcomes") or {}).get(oid)
        entries = (outcome or {}).get("players", {}).get("0") or []
        closing = _closing_price(entries, kickoff)
        if closing is None:
            return None
        prices[selection] = closing[0]
        latest = closing[1] if latest is None else max(latest, closing[1])
    if latest is None or kickoff - latest > CLOSING_MAX_STALENESS:
        return None
    if not plausible_market(BOOKMAKER, list(prices.values())):
        return None  # soma de probabilidades impossível: erro de dado
    return prices


def closing_quotes(body: dict[str, Any], kickoff: datetime, ah: dict[str, AhLine]) -> list[ClosingQuote]:
    markets = ((body.get("bookmakers") or {}).get(BOOKMAKER) or {}).get("markets") or {}
    quotes: list[ClosingQuote] = []
    one_x_two = _market_closing(markets.get(MARKET_1X2), OUTCOMES_1X2, kickoff)
    if one_x_two:
        quotes += [ClosingQuote("1x2", 0.0, sel, price) for sel, price in one_x_two.items()]
    over_under = _market_closing(markets.get(MARKET_OU25), OUTCOMES_OU, kickoff)
    if over_under:
        quotes += [ClosingQuote("ou", 2.5, sel, price) for sel, price in over_under.items()]
    # Linha principal do handicap: a de preços mais equilibrados (probabilidade do mandante mais perto de 50%).
    best: tuple[float, float, dict[str, float]] | None = None
    for market_id, line in ah.items():
        prices = _market_closing(
            markets.get(market_id), {line.home_outcome: "home", line.away_outcome: "away"}, kickoff
        )
        if not prices:
            continue
        home_share = (1 / prices["home"]) / (1 / prices["home"] + 1 / prices["away"])
        if best is None or abs(home_share - 0.5) < best[0]:
            best = (abs(home_share - 0.5), line.handicap, prices)
    if best is not None:
        quotes += [ClosingQuote("ah", best[1], sel, price) for sel, price in best[2].items()]
    return quotes


# --- pareamento e gravação ------------------------------------------------------------------------------------------


def seasons_around(league: League, start: datetime, end: datetime) -> list[str]:
    if league.calendar == "year":
        return [str(year) for year in range(start.year, end.year + 1)]
    first = start.year - 1 if start.month < 7 else start.year
    last = end.year - 1 if end.month < 7 else end.year
    return [europe_season_label(year) for year in range(first, last + 1)]


def link_fixtures(db: Session, league: League, fixtures: list[PapiFixture]) -> tuple[dict[str, Match], list[str]]:
    """Devolve {id do jogo na OddsPapi: jogo do banco} e os times sem par."""
    if not fixtures:
        return {}, []
    start = min(f.kickoff_utc for f in fixtures)
    end = max(f.kickoff_utc for f in fixtures)
    seasons = seasons_around(league, start, end)
    names: dict[Hashable, str] = {}
    for f in fixtures:
        names[f.home_id] = f.home
        names[f.away_id] = f.away
    games = [SourceGame(f.scheduled_utc, f.home_id, f.away_id) for f in fixtures]
    known = known_matches(db, league, seasons, exclude_source=SOURCE)
    mapping, unmatched = resolve_teams(db, SOURCE, league, names, games, known, VOTE_WINDOW, use_score=False)

    by_teams: dict[tuple[int, int], list[Match]] = defaultdict(list)
    for match in db.scalars(select(Match).where(Match.league == league.id, Match.season.in_(seasons))):
        by_teams[(match.home_team_id, match.away_team_id)].append(match)
    linked: dict[str, Match] = {}
    for f in fixtures:
        home, away = mapping.get(f.home_id), mapping.get(f.away_id)
        if home is None or away is None:
            continue
        candidates = [
            m for m in by_teams.get((home, away), []) if abs(as_utc(m.kickoff_utc) - f.scheduled_utc) <= MATCH_WINDOW
        ]
        if candidates:
            linked[f.id] = min(candidates, key=lambda m: abs(as_utc(m.kickoff_utc) - f.scheduled_utc))
    return linked, unmatched


def store_closing(db: Session, match: Match, quotes: Iterable[ClosingQuote]) -> int:
    db.execute(delete(OddsQuote).where(OddsQuote.match_id == match.id, OddsQuote.source == SOURCE))
    rows = [
        {
            "match_id": match.id,
            "kickoff_utc": match.kickoff_utc,
            "source": SOURCE,
            "bookmaker": BOOKMAKER,
            "market": q.market,
            "line": q.line,
            "selection": q.selection,
            "phase": "closing",
            "price": q.price,
        }
        for q in quotes
    ]
    if rows:
        db.execute(insert(OddsQuote), rows)
    return len(rows)


# --- cache em disco -------------------------------------------------------------------------------------------------


class HistoryCache:
    """Uma série por jogo, comprimida. Jogos sem histórico (404) também ficam marcados para não repetir a chamada."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def _path(self, fixture_id: str) -> Path:
        return self.root / f"{fixture_id}.json.gz"

    def _missing(self, fixture_id: str) -> Path:
        return self.root / f"{fixture_id}.none"

    def get(self, fixture_id: str) -> dict[str, Any] | None | bool:
        """O corpo guardado, None se a fonte disse que não há histórico, False se ainda não foi baixado."""
        if self._path(fixture_id).exists():
            data: dict[str, Any] = json.loads(gzip.decompress(self._path(fixture_id).read_bytes()))
            return data
        if self._missing(fixture_id).exists():
            return None
        return False

    def put(self, fixture_id: str, body: dict[str, Any] | None) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        if body is None:
            self._missing(fixture_id).write_text("")
        else:
            self._path(fixture_id).write_bytes(gzip.compress(json.dumps(body).encode()))


def import_league(
    db: Session,
    league: League,
    api_key: str,
    cache: HistoryCache,
    ah: dict[str, AhLine],
    pause: Callable[[float], None],
    now: datetime,
    fetch: Callable[..., HttpResponse] = get_json,
    progress: Callable[[str], None] = lambda _: None,
    limit: int | None = None,
    fixtures_body: Callable[[League], object] | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> ImportSummary:
    """Uma chamada paga (a lista de jogos do torneio, se `fixtures_body` não a trouxer de um cache) e uma chamada
    grátis por jogo encerrado ainda sem histórico em disco."""
    summary = ImportSummary(league.id)
    body = (
        fixtures_body(league)
        if fixtures_body is not None
        else call("fixtures", api_key, fetch, tournamentId=TOURNAMENTS[league.id])
    )
    fixtures = [
        f for f in parse_fixtures(body) if f.status == 2 and HISTORY_START <= f.kickoff_utc <= now - timedelta(hours=3)
    ]
    summary.fixtures = len(fixtures)
    linked, summary.unmatched_teams = link_fixtures(db, league, fixtures)
    db.commit()
    summary.linked = len(linked)
    summary.unlinked_fixtures = len(fixtures) - len(linked)

    done = 0
    last_call: float | None = None
    for fixture in sorted(fixtures, key=lambda f: f.kickoff_utc):
        match = linked.get(fixture.id)
        if match is None:
            continue
        cached = cache.get(fixture.id)
        if cached is False:
            if limit is not None and summary.downloaded >= limit:
                continue  # o limite vale só para downloads novos; o cache é sempre reprocessado
            # Os 5 s exigidos contam do início da chamada anterior: o tempo de resposta já entra na espera.
            waited = 0.0 if last_call is None else clock() - last_call
            pause(max(0.0, SECONDS_BETWEEN_HISTORY_CALLS - waited))
            last_call = clock()
            try:
                raw = fetch_history(api_key, fixture.id, pause, fetch)
                history: dict[str, Any] | None = keep_markets(raw, ah)
            except OddsPapiError as error:
                if error.code != "not_found":
                    raise
                history = None
            cache.put(fixture.id, history)
            summary.downloaded += 1
        else:
            history = cached if isinstance(cached, dict) else None
            summary.cached += 1
        if history is None:
            summary.without_history += 1
            store_closing(db, match, [])
        else:
            quotes = closing_quotes(history, fixture.scheduled_utc, ah)
            store_closing(db, match, quotes)
            for market in {q.market for q in quotes}:
                summary.with_closing[market] += 1
        done += 1
        if done % 25 == 0:
            db.commit()
            progress(f"  {league.name}: {done} de {summary.linked} jogos")
    ids = ",".join(sorted(linked))
    db.add(
        DataImport(
            source=SOURCE,
            league=league.id,
            season=seasons_around(league, now, now)[-1],
            file_sha256=hashlib.sha256(ids.encode()).hexdigest(),
            matches=done,
            quotes=sum(summary.with_closing.values()),
            skipped_rows=summary.unlinked_fixtures,
        )
    )
    db.commit()
    return summary
