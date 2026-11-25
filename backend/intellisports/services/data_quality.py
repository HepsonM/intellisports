"""Relatório de qualidade dos dados históricos: cobertura e margem medida por mercado e casa."""

from dataclasses import dataclass

from sqlalchemy import and_, case, distinct, func, or_, select
from sqlalchemy.orm import Session

from intellisports.models import Match, OddsQuote
from intellisports.services.leagues import ALL_LEAGUES
from intellisports.services.odds_math import EXCHANGES, PLAUSIBLE_OVERROUND, PLAUSIBLE_OVERROUND_EXCHANGE

# Casas mostradas no relatório (as outras ficam no banco, mas poluiriam a tabela).
REPORT_BOOKMAKERS = ("pinnacle", "betfair_exchange", "bet365", "market_avg")


@dataclass(frozen=True)
class SeasonCoverage:
    league: str
    season: str
    matches: int
    with_time: int
    with_stats: int
    with_xg: int
    closing_1x2: dict[str, int]


@dataclass(frozen=True)
class MarginRow:
    league: str
    market: str
    bookmaker: str
    phase: str
    mean_margin: float
    markets: int


def coverage(db: Session) -> list[SeasonCoverage]:
    base = db.execute(
        select(
            Match.league,
            Match.season,
            func.count(),
            func.sum(case((Match.kickoff_has_time, 1), else_=0)),
            func.count(Match.home_shots),
            func.count(Match.home_xg),
        )
        # Jogos criados pelo ao vivo (copas, Série B) não são histórico de odds.
        .where(Match.status == "finished", Match.league.in_(list(ALL_LEAGUES)))
        .group_by(Match.league, Match.season)
        .order_by(Match.league, Match.season)
    ).all()
    closing = db.execute(
        select(Match.league, Match.season, OddsQuote.bookmaker, func.count(distinct(OddsQuote.match_id)))
        .join(Match, Match.id == OddsQuote.match_id)
        .where(
            OddsQuote.market == "1x2",
            OddsQuote.phase == "closing",
            OddsQuote.bookmaker.in_(REPORT_BOOKMAKERS),
            # Mesma base do total: só jogos encerrados. O calendário grátis atrasa o status, e um jogo já com
            # fechamento podia aparecer como "a disputar" (a Serie A chegou a mostrar 101%).
            Match.status == "finished",
        )
        .group_by(Match.league, Match.season, OddsQuote.bookmaker)
    ).all()
    by_season: dict[tuple[str, str], dict[str, int]] = {}
    for league, season, bookmaker, count in closing:
        by_season.setdefault((league, season), {})[bookmaker] = int(count)
    return [
        SeasonCoverage(
            league=league,
            season=season,
            matches=int(total),
            with_time=int(with_time or 0),
            with_stats=int(with_stats),
            with_xg=int(with_xg),
            closing_1x2={b: by_season.get((league, season), {}).get(b, 0) for b in REPORT_BOOKMAKERS},
        )
        for league, season, total, with_time, with_stats, with_xg in base
    ]


@dataclass(frozen=True)
class SourceCheck:
    """Fechamento 1X2 da Pinnacle (OddsPapi) contra uma referência do football-data.co.uk, nos mesmos jogos."""

    league: str
    reference: str
    matches: int
    mean_abs_diff: float  # média de |p_pinnacle − p_referência| nas 3 seleções, probabilidades sem margem
    mean_home_diff: float  # média de p_pinnacle(casa) − p_referência(casa): mostra viés sistemático
    pinnacle_margin: float  # margem média da Pinnacle nesses jogos


def _fair_1x2(rows: list[tuple[int, str, float]]) -> dict[int, dict[str, float]]:
    prices: dict[int, dict[str, float]] = {}
    for match_id, selection, price in rows:
        prices.setdefault(match_id, {})[selection] = price
    fair: dict[int, dict[str, float]] = {}
    for match_id, sel in prices.items():
        if len(sel) == 3:
            total = sum(1 / p for p in sel.values())
            fair[match_id] = {s: (1 / p) / total for s, p in sel.items()} | {"_margin": total - 1}
    return fair


def source_check(db: Session) -> list[SourceCheck]:
    def closing(source: str, bookmaker: str) -> list[tuple[str, int, str, float]]:
        rows = db.execute(
            select(Match.league, OddsQuote.match_id, OddsQuote.selection, OddsQuote.price)
            .join(Match, Match.id == OddsQuote.match_id)
            .where(
                OddsQuote.source == source,
                OddsQuote.bookmaker == bookmaker,
                OddsQuote.market == "1x2",
                OddsQuote.phase == "closing",
            )
        ).all()
        return [(league, int(match_id), selection, float(price)) for league, match_id, selection, price in rows]

    papi_rows = closing("oddspapi", "pinnacle")
    league_of = {match_id: league for league, match_id, _, _ in papi_rows}
    papi = _fair_1x2([(m, s, p) for _, m, s, p in papi_rows])
    result: list[SourceCheck] = []
    for reference in ("betfair_exchange", "market_avg"):
        ref = _fair_1x2([(m, s, p) for _, m, s, p in closing("football_data_co_uk", reference) if m in papi])
        by_league: dict[str, list[int]] = {}
        for match_id in papi.keys() & ref.keys():
            by_league.setdefault(league_of[match_id], []).append(match_id)
        for league, ids in sorted(by_league.items()):
            diffs = [abs(papi[m][s] - ref[m][s]) for m in ids for s in ("home", "draw", "away")]
            result.append(
                SourceCheck(
                    league=league,
                    reference=reference,
                    matches=len(ids),
                    mean_abs_diff=sum(diffs) / len(diffs),
                    mean_home_diff=sum(papi[m]["home"] - ref[m]["home"] for m in ids) / len(ids),
                    pinnacle_margin=sum(papi[m]["_margin"] for m in ids) / len(ids),
                )
            )
    return result


def margins(db: Session, season_from: str | None = None) -> list[MarginRow]:
    """Margem média (soma das probabilidades implícitas − 1) de cada mercado completo, por liga, casa e momento.

    Só o football-data.co.uk: misturar fontes misturaria momentos de coleta diferentes. A Pinnacle da OddsPapi
    aparece em `source_check`.
    """
    per_market = (
        select(
            OddsQuote.match_id,
            OddsQuote.bookmaker,
            OddsQuote.market,
            OddsQuote.phase,
            (func.sum(1.0 / OddsQuote.price) - 1.0).label("margin"),
            func.count().label("n"),
        )
        .where(OddsQuote.bookmaker.in_(REPORT_BOOKMAKERS), OddsQuote.source == "football_data_co_uk")
        .group_by(OddsQuote.match_id, OddsQuote.bookmaker, OddsQuote.market, OddsQuote.line, OddsQuote.phase)
        .subquery()
    )
    complete = or_(
        and_(per_market.c.market == "1x2", per_market.c.n == 3),
        and_(per_market.c.market != "1x2", per_market.c.n == 2),
    )
    # Mesma regra de plausibilidade da importação e do Avaliador (odds_math.plausible_market): fora da faixa é erro.
    low, high = PLAUSIBLE_OVERROUND
    ex_low, ex_high = PLAUSIBLE_OVERROUND_EXCHANGE
    plausible = or_(
        and_(
            per_market.c.bookmaker.in_(EXCHANGES),
            per_market.c.margin.between(ex_low - 1.0, ex_high - 1.0),
        ),
        and_(
            per_market.c.bookmaker.not_in(EXCHANGES),
            per_market.c.margin.between(low - 1.0, high - 1.0),
        ),
    )
    query = (
        select(
            Match.league,
            per_market.c.market,
            per_market.c.bookmaker,
            per_market.c.phase,
            func.avg(per_market.c.margin),
            func.count(),
        )
        .join(Match, Match.id == per_market.c.match_id)
        .where(complete, plausible)
        .group_by(Match.league, per_market.c.market, per_market.c.bookmaker, per_market.c.phase)
        .order_by(Match.league, per_market.c.market, per_market.c.bookmaker, per_market.c.phase)
    )
    if season_from is not None:
        query = query.where(Match.season >= season_from)
    return [
        MarginRow(league, market, bookmaker, phase, float(mean), int(n))
        for league, market, bookmaker, phase, mean, n in db.execute(query).all()
    ]
