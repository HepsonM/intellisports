"""Leitor dos CSVs do football-data.co.uk (resultados, estatísticas e odds com fechamento).

Termos da fonte: uso pessoal, sem redistribuição. O download é lento (uma requisição a cada poucos segundos) e os
arquivos ficam em cache local (`backend/data/raw`, fora do Git); temporadas encerradas não são baixadas de novo.

O formato muda entre temporadas (Betbrain até 2018/19, fechamento completo desde 2019/20, xG e sem Pinnacle em
2026/27); o leitor procura cada coluna pelo nome e ignora o que não existir.

Fuso dos horários: a fonte não documenta. Os dados indicam horário do Reino Unido também no Brasil (ex.: Palmeiras x
Portuguesa, 19/05/2012, "22:30" = 18:30 em Brasília). Tratado como Europe/London; a conferir contra o
football-data.org (que dá o horário em UTC).
"""

import csv
import io
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

from intellisports.services.leagues import League, europe_season_code
from intellisports.services.odds_math import plausible_market

SOURCE = "football_data_co_uk"
BASE_URL = "https://football-data.co.uk"
SOURCE_TZ = ZoneInfo("Europe/London")

PRE_CLOSING = "pre_closing"
CLOSING = "closing"

# Prefixo da coluna -> casa. A ordem não importa: cada coluna é montada como prefixo + sufixo e precisa existir.
BOOKMAKERS_1X2 = {
    "B365": "bet365",
    "BFD": "betfred",
    "BMGM": "betmgm",
    "BV": "betvictor",
    "VC": "betvictor",
    "BW": "betandwin",
    "CL": "coral",
    "IW": "interwetten",
    "LB": "ladbrokes",
    "PP": "paddypower",
    "PS": "pinnacle",
    "SKB": "skybet",
    "WH": "williamhill",
    "1XB": "1xbet",
    "BFE": "betfair_exchange",
    "Max": "market_max",
    "Avg": "market_avg",
}
BETBRAIN_1X2 = {"BbMx": "market_max", "BbAv": "market_avg"}  # só pré-fechamento (até 2018/19)
BOOKMAKERS_OU = {
    "B365": "bet365",
    "P": "pinnacle",
    "BFE": "betfair_exchange",
    "Max": "market_max",
    "Avg": "market_avg",
    "BbMx": "market_max",
    "BbAv": "market_avg",
}
BOOKMAKERS_AH = BOOKMAKERS_OU

_STATS = {
    "HS": "home_shots",
    "AS": "away_shots",
    "HST": "home_shots_on_target",
    "AST": "away_shots_on_target",
    "HC": "home_corners",
    "AC": "away_corners",
    "HF": "home_fouls",
    "AF": "away_fouls",
    "HY": "home_yellow",
    "AY": "away_yellow",
    "HR": "home_red",
    "AR": "away_red",
}


@dataclass(frozen=True)
class ParsedQuote:
    bookmaker: str
    market: str
    line: float
    selection: str
    phase: str
    price: float


@dataclass
class ParsedMatch:
    league: str
    season: str
    kickoff_utc: datetime
    kickoff_has_time: bool
    home: str
    away: str
    home_goals: int
    away_goals: int
    home_goals_ht: int | None = None
    away_goals_ht: int | None = None
    stats: dict[str, int] = field(default_factory=dict)
    home_xg: float | None = None
    away_xg: float | None = None
    referee: str | None = None
    quotes: list[ParsedQuote] = field(default_factory=list)


@dataclass
class ParseResult:
    matches: list[ParsedMatch]
    skipped_rows: int


def file_url(league: League, season: str) -> str:
    if league.calendar == "year":
        return f"{BASE_URL}/new/{league.football_data_co_uk}.csv"
    return f"{BASE_URL}/mmz4281/{europe_season_code(int(season[:4]))}/{league.football_data_co_uk}.csv"


def decode(raw: bytes) -> str:
    """Arquivos recentes vêm em UTF-8 com BOM; alguns antigos, em Windows-1252."""
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252")


def parse_date(value: str) -> date:
    day, month, year = value.strip().split("/")
    full_year = int(year) + 2000 if len(year) == 2 else int(year)
    return date(full_year, int(month), int(day))


def kickoff_utc(day: date, hhmm: str | None) -> tuple[datetime, bool]:
    if hhmm:
        hour, minute = (int(part) for part in hhmm.strip().split(":"))
        local = datetime.combine(day, time(hour, minute), tzinfo=SOURCE_TZ)
        return local.astimezone(UTC), True
    return datetime.combine(day, time(0, 0), tzinfo=SOURCE_TZ).astimezone(UTC), False


def _int(value: str | None) -> int | None:
    if value is None or not value.strip():
        return None
    try:
        return int(float(value))
    except ValueError:
        return None


def _float(value: str | None) -> float | None:
    if value is None or not value.strip():
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _price(row: dict[str, str], column: str) -> float | None:
    price = _float(row.get(column))
    return price if price is not None and price > 1.0 else None


def _complete(row: dict[str, str], columns: list[str]) -> list[float] | None:
    """Todas as seleções do mercado precisam ter odd válida; mercado incompleto é descartado."""
    prices = [_price(row, column) for column in columns]
    return None if any(p is None for p in prices) else [p for p in prices if p is not None]


def _quotes(row: dict[str, str]) -> list[ParsedQuote]:
    quotes: list[ParsedQuote] = []

    def add(bookmaker: str, market: str, line: float, phase: str, selections: list[str], columns: list[str]) -> None:
        prices = _complete(row, columns)
        # Mercado com soma de probabilidades impossível é erro da fonte: fica de fora (ver odds_math.plausible_market).
        if prices is not None and plausible_market(bookmaker, prices):
            quotes.extend(
                ParsedQuote(bookmaker, market, line, sel, phase, price)
                for sel, price in zip(selections, prices, strict=True)
            )

    one_x_two = ["home", "draw", "away"]
    for prefix, bookmaker in BOOKMAKERS_1X2.items():
        add(bookmaker, "1x2", 0.0, PRE_CLOSING, one_x_two, [f"{prefix}{s}" for s in "HDA"])
        add(bookmaker, "1x2", 0.0, CLOSING, one_x_two, [f"{prefix}C{s}" for s in "HDA"])
    for prefix, bookmaker in BETBRAIN_1X2.items():
        add(bookmaker, "1x2", 0.0, PRE_CLOSING, one_x_two, [f"{prefix}{s}" for s in "HDA"])

    over_under = ["over", "under"]
    for prefix, bookmaker in BOOKMAKERS_OU.items():
        add(bookmaker, "ou", 2.5, PRE_CLOSING, over_under, [f"{prefix}>2.5", f"{prefix}<2.5"])
        add(bookmaker, "ou", 2.5, CLOSING, over_under, [f"{prefix}C>2.5", f"{prefix}C<2.5"])

    sides = ["home", "away"]
    pre_line = _float(row.get("AHh"))
    if pre_line is None:
        pre_line = _float(row.get("BbAHh"))
    closing_line = _float(row.get("AHCh"))
    for prefix, bookmaker in BOOKMAKERS_AH.items():
        if pre_line is not None:
            add(bookmaker, "ah", pre_line, PRE_CLOSING, sides, [f"{prefix}AHH", f"{prefix}AHA"])
        if closing_line is not None:
            add(bookmaker, "ah", closing_line, CLOSING, sides, [f"{prefix}CAHH", f"{prefix}CAHA"])

    # Mesma casa vinda de dois prefixos (ex.: BV e VC, Max e BbMx): fica a primeira.
    unique: dict[tuple[str, str, float, str, str], ParsedQuote] = {}
    for quote in quotes:
        unique.setdefault((quote.bookmaker, quote.market, quote.line, quote.selection, quote.phase), quote)
    return list(unique.values())


def parse_csv(text: str, league: League, season: str) -> ParseResult:
    """Lê um arquivo. No Brasil (arquivo único com todas as temporadas), filtra a temporada pedida."""
    reader = csv.DictReader(io.StringIO(text))
    matches: list[ParsedMatch] = []
    skipped = 0
    for raw_row in reader:
        row = {(key or "").strip(): (value or "").strip() for key, value in raw_row.items() if key}
        if league.calendar == "year":
            if row.get("Season") != season:
                continue
            home, away, hg, ag = row.get("Home"), row.get("Away"), row.get("HG"), row.get("AG")
        else:
            home, away, hg, ag = row.get("HomeTeam"), row.get("AwayTeam"), row.get("FTHG"), row.get("FTAG")
        home_goals, away_goals = _int(hg), _int(ag)
        if not row.get("Date") or not home or not away or home_goals is None or away_goals is None:
            skipped += 1
            continue
        try:
            kickoff, has_time = kickoff_utc(parse_date(row["Date"]), row.get("Time") or None)
        except ValueError:
            skipped += 1
            continue
        stats = {name: value for column, name in _STATS.items() if (value := _int(row.get(column))) is not None}
        matches.append(
            ParsedMatch(
                league=league.id,
                season=season,
                kickoff_utc=kickoff,
                kickoff_has_time=has_time,
                home=home,
                away=away,
                home_goals=home_goals,
                away_goals=away_goals,
                home_goals_ht=_int(row.get("HTHG")),
                away_goals_ht=_int(row.get("HTAG")),
                stats=stats,
                home_xg=_float(row.get("HxG")),
                away_xg=_float(row.get("AxG")),
                referee=row.get("Referee") or None,
                quotes=_quotes(row),
            )
        )
    return ParseResult(matches=matches, skipped_rows=skipped)
