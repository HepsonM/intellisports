"""Estratégia por condições (Máquina do tempo): indica uma seleção quando todas as condições batem, só com o passado.

O estado é atualizado jogo a jogo pelo motor do Avaliador (prever antes, aprender depois do resultado): os últimos 10
jogos de cada time (pontos, gols feitos e sofridos, data), a tabela de cada liga e temporada, e os últimos 5 confrontos
diretos. As condições de preço usam só a foto de odds da decisão (sexta/terça).

Condições aceitas (todas opcionais, menos mercado e seleção):
- `market` (1x2, ou, ah) e `selection` (home, draw, away, over, under);
- `price_source` (market_avg, pinnacle, bet365, best_named): a mesma do motor; a faixa de odd fica no motor;
- `prob_min`/`prob_max`: chance da seleção pela casa sem margem (Pinnacle; sem ela, a média das casas);
- `ev_min`: valor contra a chance justa da Pinnacle (odd da fonte × chance justa − 1);
- `home_form_min`/`home_form_max`/`away_form_min`/`away_form_max`: pontos nos últimos 5 jogos (0 a 15);
- `home_scored_min`/`away_scored_min`/`home_conceded_min`/`away_conceded_min`: média de gols nos últimos 10;
- `home_rest_min`/`away_rest_min`: dias desde o último jogo;
- `position_gap_min`/`position_gap_max`: posição do visitante − posição do mandante (positivo = mandante acima);
- `h2h_home_wins_min`: vitórias do mandante de hoje nos últimos 5 confrontos diretos.
"""

from collections import defaultdict, deque
from datetime import datetime
from typing import Any

from intellisports.evaluation.dataset import MatchInfo, MatchResult
from intellisports.evaluation.forecast import Forecast
from intellisports.evaluation.settlement import SELECTIONS
from intellisports.evaluation.staking import NAMED_BOOKS
from intellisports.services.odds_math import fair_probabilities

PARAMS = {
    "market", "selection", "price_source", "prob_min", "prob_max", "ev_min",
    "home_form_min", "home_form_max", "away_form_min", "away_form_max", "home_scored_min", "away_scored_min",
    "home_conceded_min", "away_conceded_min", "home_rest_min", "away_rest_min", "position_gap_min",
    "position_gap_max", "h2h_home_wins_min",
}  # fmt: skip


def _book(info: MatchInfo, book: str, market: str) -> dict[str, float] | None:
    for (b, m, _), prices in info.pre_closing.items():
        if b == book and m == market and set(prices) == set(SELECTIONS[market]):
            return prices
    return None


def price(info: MatchInfo, source: str, market: str, selection: str) -> float | None:
    if source == "best_named":
        odds = [p[selection] for b in NAMED_BOOKS if (p := _book(info, b, market))]
        return max(odds) if odds else None
    prices = _book(info, source, market)
    return prices[selection] if prices else None


def fair(info: MatchInfo, market: str, selection: str, books: tuple[str, ...]) -> float | None:
    """Chance sem margem da seleção, na primeira casa da lista que tiver o mercado completo."""
    for book in books:
        prices = _book(info, book, market)
        if prices:
            sides = SELECTIONS[market]
            probs = dict(zip(sides, fair_probabilities([prices[s] for s in sides]), strict=True))
            return probs[selection]
    return None


class ConditionsModel:
    def __init__(self, **params: Any) -> None:
        unknown = set(params) - PARAMS
        if unknown:
            raise ValueError(f"Condição desconhecida: {', '.join(sorted(unknown))}.")
        self.p = params
        self.market = str(params["market"])
        self.selection = str(params["selection"])
        if self.selection not in SELECTIONS.get(self.market, ()):
            raise ValueError("Seleção inválida para o mercado.")
        self.games: dict[int, deque[tuple[datetime, int, int, int]]] = defaultdict(lambda: deque(maxlen=10))
        self.table: dict[tuple[str, str], dict[int, list[int]]] = defaultdict(lambda: defaultdict(lambda: [0, 0, 0]))
        self.h2h: dict[frozenset[int], deque[int | None]] = defaultdict(lambda: deque(maxlen=5))

    # --- estado ------------------------------------------------------------------------------------------------------

    def _form(self, team: int) -> int | None:
        last = list(self.games[team])[-5:]
        return sum(g[1] for g in last) if len(last) == 5 else None

    def _avg(self, team: int, index: int) -> float | None:
        games = self.games[team]
        values = [g[2] for g in games] if index == 2 else [g[3] for g in games]
        return sum(values) / len(values) if len(values) >= 5 else None

    def _rest(self, team: int, when: datetime) -> float | None:
        games = self.games[team]
        return (when - games[-1][0]).total_seconds() / 86400 if games else None

    def _position(self, league: str, season: str, team: int) -> int | None:
        rows = self.table[(league, season)]
        if team not in rows or min((r[2] for r in rows.values()), default=0) < 3:
            return None  # começo de temporada: a tabela ainda não diz nada
        order = sorted(rows, key=lambda t: (-rows[t][0], -rows[t][1]))
        return order.index(team) + 1

    # --- previsão e aprendizado --------------------------------------------------------------------------------------

    def _ok(self, key: str, value: float | None, lower: bool) -> bool:
        limit = self.p.get(key)
        if limit is None:
            return True
        if value is None:
            return False
        return value >= float(limit) if lower else value <= float(limit)

    def predict(self, match: MatchInfo) -> Forecast | None:
        p, home, away, when = self.p, match.home_team_id, match.away_team_id, match.kickoff_utc
        checks = [
            ("home_form_min", self._form(home), True),
            ("home_form_max", self._form(home), False),
            ("away_form_min", self._form(away), True),
            ("away_form_max", self._form(away), False),
            ("home_scored_min", self._avg(home, 2), True),
            ("away_scored_min", self._avg(away, 2), True),
            ("home_conceded_min", self._avg(home, 3), True),
            ("away_conceded_min", self._avg(away, 3), True),
            ("home_rest_min", self._rest(home, when), True),
            ("away_rest_min", self._rest(away, when), True),
        ]
        if p.get("position_gap_min") is not None or p.get("position_gap_max") is not None:
            ph = self._position(match.league, match.season, home)
            pa = self._position(match.league, match.season, away)
            gap = pa - ph if ph is not None and pa is not None else None
            checks += [("position_gap_min", gap, True), ("position_gap_max", gap, False)]
        if p.get("h2h_home_wins_min") is not None:
            past = self.h2h[frozenset((home, away))]
            checks.append(("h2h_home_wins_min", sum(1 for w in past if w == home) if past else None, True))
        if p.get("prob_min") is not None or p.get("prob_max") is not None:
            prob = fair(match, self.market, self.selection, ("pinnacle", "market_avg"))
            checks += [("prob_min", prob, True), ("prob_max", prob, False)]
        if p.get("ev_min") is not None:
            odd = price(match, str(p.get("price_source", "market_avg")), self.market, self.selection)
            sharp = fair(match, self.market, self.selection, ("pinnacle",))
            checks.append(("ev_min", odd * sharp - 1 if odd and sharp else None, True))
        if not all(self._ok(key, value, lower) for key, value, lower in checks):
            return None
        return Forecast(picks={self.market: self.selection})

    def update(self, result: MatchResult) -> None:
        info, hg, ag = result.info, result.home_goals, result.away_goals
        home_pts, away_pts = (3, 0) if hg > ag else ((0, 3) if ag > hg else (1, 1))
        self.games[info.home_team_id].append((info.kickoff_utc, home_pts, hg, ag))
        self.games[info.away_team_id].append((info.kickoff_utc, away_pts, ag, hg))
        rows = self.table[(info.league, info.season)]
        for team, pts, gd in ((info.home_team_id, home_pts, hg - ag), (info.away_team_id, away_pts, ag - hg)):
            rows[team][0] += pts
            rows[team][1] += gd
            rows[team][2] += 1
        winner = info.home_team_id if hg > ag else (info.away_team_id if ag > hg else None)
        self.h2h[frozenset((info.home_team_id, info.away_team_id))].append(winner)
