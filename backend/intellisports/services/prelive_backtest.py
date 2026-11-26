"""Backtest das regras pré-live nos jogos históricos com odds (5 ligas, Europa desde 2016/17).

Para cada jogo, na ordem do tempo:
- **frequências** dos últimos 10 jogos em casa do mandante e 10 fora do visitante, só com jogos **anteriores** ao apito
  (a mesma conta da tabela de Frequências, com o mesmo mínimo de jogos);
- **decisão** com a odd de **pré-fechamento** (sexta ou terça, a hora da decisão do Avaliador): o preço é a média das
  casas e a chance de referência é a da Pinnacle sem margem (sem ela, a da média);
- **CLV** contra o **fechamento** sem margem, separado por referência (Pinnacle e média): odd ÷ odd justa − 1;
- **liquidação** pelo placar final.

Critérios de aprovação, os mesmos da Fase 3: 300+ apostas; CLV médio > 0 com p < 0,05 contra a Pinnacle (sem ela, a
média); ROI positivo em 60%+ das temporadas. O Brasileirão fica de fora: o histórico dele não tem pré-fechamento.

O backtest mede uma regra **já registrada** (a hipótese foi escrita antes): não soma no N de novo. O resultado oficial
é o da primeira execução daquela configuração; as seguintes aparecem, mas não substituem a oficial.
"""

import bisect
import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.evaluation import stats
from intellisports.models import AlertRule, Match, OddsQuote, PreliveBacktest, as_utc
from intellisports.services import frequencies, odds_math, prelive
from intellisports.services.leagues import LEAGUES

MIN_BETS = 300
CLV_MAX_P = 0.05
SEASONS_POSITIVE = 0.6
DECISION_PHASE = "pre_closing"
CLOSING_PHASE = "closing"
EUROPE = [code for code, league in LEAGUES.items() if league.calendar == "europe"]


def config_hash(config: prelive.PreliveConfig) -> str:
    return hashlib.sha256(json.dumps(config.model_dump(), sort_keys=True).encode()).hexdigest()


@dataclass(frozen=True)
class Past:
    kickoff: datetime
    outcomes: dict[str, bool | None]


class History:
    """Jogos encerrados por time (em casa e fora), em ordem de data, para as frequências sem olhar o futuro."""

    def __init__(self, matches: list[Match]) -> None:
        self.home: dict[int, list[Past]] = defaultdict(list)
        self.away: dict[int, list[Past]] = defaultdict(list)
        for m in sorted(matches, key=lambda x: as_utc(x.kickoff_utc)):
            past = Past(as_utc(m.kickoff_utc), frequencies._outcomes(m))
            self.home[m.home_team_id].append(past)
            self.away[m.away_team_id].append(past)
        self._keys = {("home", team): [p.kickoff for p in games] for team, games in self.home.items()} | {
            ("away", team): [p.kickoff for p in games] for team, games in self.away.items()
        }

    def recent(self, side: str, team_id: int, before: datetime) -> list[Past]:
        games = (self.home if side == "home" else self.away).get(team_id, [])
        cut = bisect.bisect_left(self._keys.get((side, team_id), []), before)
        return games[max(0, cut - frequencies.GAMES_PER_SIDE) : cut]

    def row(self, match: Match) -> frequencies.MatchRow:
        kickoff = as_utc(match.kickoff_utc)
        home_games = self.recent("home", match.home_team_id, kickoff)
        away_games = self.recent("away", match.away_team_id, kickoff)
        outcomes = [p.outcomes for p in [*home_games, *away_games]]
        return frequencies.MatchRow(
            match_id=match.id,
            league=match.league,
            kickoff_utc=kickoff,
            status=match.status,
            home="",
            away="",
            home_goals=match.home_goals,
            away_goals=match.away_goals,
            home_games=len(home_games),
            away_games=len(away_games),
            cells=[frequencies._cell(k, [o[k] for o in outcomes], {}) for k in frequencies.MARKETS],
        )


Book = dict[tuple[int, str, str, str], dict[str, float]]  # (jogo, fase, casa, mercado) -> {seleção: odd}


def load_book(db: Session, leagues: list[str]) -> Book:
    book: Book = defaultdict(dict)
    query = (
        select(OddsQuote)
        .join(Match, Match.id == OddsQuote.match_id)
        .where(
            Match.league.in_(leagues),
            OddsQuote.phase.in_((DECISION_PHASE, CLOSING_PHASE)),
            OddsQuote.bookmaker.in_(("market_avg", "pinnacle")),
            OddsQuote.market.in_(("1x2", "ou")),
        )
    )
    for q in db.scalars(query.execution_options(yield_per=5000)):
        if q.market == "ou" and abs(q.line - 2.5) > 1e-9:
            continue
        key = "1x2" if q.market == "1x2" else "ou2.5"
        book[(q.match_id, q.phase, q.bookmaker, key)][q.selection] = float(q.price)
    return book


KEYS = {"1x2": ["home", "draw", "away"], "ou2.5": ["over", "under"]}


def _fair(book: Book, match_id: int, phase: str, bookmaker: str, market: str, selection: str) -> float | None:
    prices = book.get((match_id, phase, bookmaker, market))
    keys = KEYS[market]
    if not prices or not all(k in prices for k in keys):
        return None
    return odds_math.fair_probabilities([prices[k] for k in keys])[keys.index(selection)]


def run(db: Session, config: prelive.PreliveConfig) -> dict[str, Any]:
    leagues = [lg for lg in (config.leagues or EUROPE) if lg in EUROPE]
    history = History(
        list(
            db.scalars(
                select(Match).where(
                    Match.status == "finished", Match.home_goals.is_not(None), Match.away_goals.is_not(None)
                )
            )
        )
    )
    targets = list(
        db.scalars(
            select(Match)
            .where(
                Match.league.in_(leagues),
                Match.status == "finished",
                Match.home_goals.is_not(None),
                Match.away_goals.is_not(None),
            )
            .order_by(Match.kickoff_utc)
        )
    )
    book = load_book(db, leagues)
    _, _, market, selection = prelive.TARGET_MAP[config.target]
    bets: list[dict[str, Any]] = []
    evaluated = 0
    for match in targets:
        prices = book.get((match.id, DECISION_PHASE, "market_avg", market))
        if not prices or selection not in prices:
            continue
        evaluated += 1
        odd = prices[selection]
        fair = _fair(book, match.id, DECISION_PHASE, "pinnacle", market, selection) or _fair(
            book, match.id, DECISION_PHASE, "market_avg", market, selection
        )
        if not prelive.check(config, history.row(match), odd, fair):
            continue
        profit = prelive.profit_for(match, config.target, odd)
        if profit is None:
            continue
        clv = {}
        for reference in ("pinnacle", "market_avg"):
            closing = _fair(book, match.id, CLOSING_PHASE, reference, market, selection)
            if closing:
                clv[reference] = odd * closing - 1.0
        bets.append(
            {"season": match.season, "league": match.league, "profit": profit, "odd": odd, "fair": fair, "clv": clv}
        )
    return summarize(config, bets, evaluated)


def summarize(config: prelive.PreliveConfig, bets: list[dict[str, Any]], evaluated: int) -> dict[str, Any]:
    profits = np.array([b["profit"] for b in bets], dtype=float)
    n = len(bets)
    roi = float(profits.mean()) if n else None
    ci = stats.bootstrap_ratio_ci(profits, np.ones(n)) if n >= 10 else None
    clv: dict[str, Any] = {}
    for reference in ("pinnacle", "market_avg"):
        values = np.array([b["clv"][reference] for b in bets if reference in b["clv"]], dtype=float)
        if len(values):
            test = stats.mean_test(values)
            clv[reference] = {"n": len(values), "mean": float(values.mean()), "p": test[1] if test else None}
    seasons: dict[str, list[float]] = defaultdict(list)
    for b in bets:
        seasons[b["season"]].append(b["profit"])
    by_season: list[dict[str, Any]] = [
        {"season": s, "bets": len(v), "roi": sum(v) / len(v)} for s, v in sorted(seasons.items())
    ]
    positive = sum(1 for s in by_season if float(s["roi"]) > 0) / len(by_season) if by_season else 0.0
    reference = "pinnacle" if "pinnacle" in clv else "market_avg"
    chosen = clv.get(reference)
    checks = {
        "bets": n >= MIN_BETS,
        "clv": bool(chosen and chosen["mean"] > 0 and chosen["p"] is not None and chosen["p"] < CLV_MAX_P),
        "seasons": positive >= SEASONS_POSITIVE,
    }
    hit = sum(1 for b in bets if b["profit"] > 0) / n if n else None
    market_prob = float(np.mean([b["fair"] for b in bets if b["fair"] is not None])) if n else None
    return {
        "config_hash": config_hash(config),
        "games_evaluated": evaluated,
        "bets": n,
        "hit_rate": hit,
        "market_prob": market_prob,
        "avg_odd": float(np.mean([b["odd"] for b in bets])) if n else None,
        "profit": float(profits.sum()) if n else 0.0,
        "roi": roi,
        "roi_ci": list(ci) if ci else None,
        "clv": clv,
        "clv_reference": reference,
        "seasons": by_season,
        "seasons_positive": positive,
        "checks": checks,
        "verdict": "approved" if all(checks.values()) else ("insufficient" if n < MIN_BETS else "rejected"),
        "run_at": datetime.now(UTC).isoformat(),
    }


def run_rule(db: Session, rule: AlertRule, now: datetime) -> PreliveBacktest:
    """Roda e grava. A primeira execução de cada configuração é a oficial."""
    config = prelive.PreliveConfig.model_validate(rule.config)
    digest = config_hash(config)
    official = (
        db.scalar(
            select(PreliveBacktest.id).where(PreliveBacktest.rule_id == rule.id, PreliveBacktest.config_hash == digest)
        )
        is None
    )
    row = PreliveBacktest(rule_id=rule.id, run_at=now, config_hash=digest, official=official, result=run(db, config))
    db.add(row)
    db.commit()
    return row


def official(db: Session, rule_id: int) -> PreliveBacktest | None:
    return db.scalar(
        select(PreliveBacktest).where(PreliveBacktest.rule_id == rule_id, PreliveBacktest.official.is_(True))
    )
