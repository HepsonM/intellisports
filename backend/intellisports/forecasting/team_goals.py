"""Modelo de gols por time para o Avaliador (walk-forward jogo a jogo): o mesmo molde da tela Linhas, online.

`forecasting/team_counts.py` monta as linhas de uma vez (lote) para a projeção dos próximos jogos. No Avaliador, o
modelo precisa prever antes do jogo e aprender depois do resultado, na ordem da linha do tempo, sem ver o futuro.
Este módulo guarda o mesmo estado (médias de mando da liga, últimos 20 jogos de cada time, últimos 10 no mesmo mando,
chutes no gol feitos e sofridos) e as mesmas variáveis; um teste confere que as duas formas calculam o mesmo.

A previsão é a matriz de placares de duas Poisson (gols do mandante e do visitante, independentes: σ = 0, como na
tela, conferido em `scripts/diagnose_totals.py`), de onde o Avaliador tira 1X2, mais/menos e handicap asiático.
Força relativa e jogo aberto vêm das odds de pré-fechamento (média das casas, sem margem), as mesmas que a regra de
aposta vê na hora da decisão.

**Com `dispersion=True` (Modelo 5, 30/11/2026):** a média de gols de cada time é estimada, não conhecida; a incerteza
dela engorda a cauda (placares altos mais frequentes que duas Poisson preveem). Em cada reajuste, só com os jogos de
treino: a dispersão de cada lado pelo método dos momentos (Var = μ + α·μ², α = Σ[(y − μ)² − μ] ÷ Σμ², entre 0 e
0,5) e o fator comum dos dois times (jogo aberto: os dois marcam mais juntos) pela covariância dos resíduos do mesmo
jogo (c = Σ e_m·e_v ÷ Σ μ_m·μ_v; σ = −√ln(1 + c) quando c > 0, como em `grid_markets.matrix`).

**Com `aux="xg"` (Modelo 6, 12/12/2026):** o xG feito pelo time e o sofrido pelo adversário entram no lugar dos chutes
no gol, com o mesmo encolhimento para a média da liga. O xG de um jogo só entra depois do apito dele. Como a fonte só
tem xG desde a metade de 2022/23, o jogo só é previsto (e só vira linha de treino) quando os dois times têm 5+ jogos
com xG na janela e a liga tem 100+ jogos com xG; antes disso o modelo aprenderia com xG zerado.
"""

from collections import defaultdict, deque
from datetime import datetime, timedelta
from typing import Any

import numpy as np

from intellisports.evaluation.dataset import MatchInfo, MatchResult
from intellisports.evaluation.forecast import Forecast
from intellisports.forecasting import grid_markets, team_counts

REFIT_EVERY = timedelta(days=28)
MIN_TRAIN = 600  # linhas por lado antes da primeira previsão
MAX_ALPHA = 0.5
GRID_SIZE = 11
AUX_KEYS = {"shots_on": "shots_on_target", "xg": "xg"}
MIN_XG_GAMES = 5  # jogos com xG na janela de cada time para prever com `aux="xg"`


class OnlineState:
    """O estado de `team_counts.iter_rows` atualizado jogo a jogo (só ligas, sem copas nem campo neutro)."""

    def __init__(self) -> None:
        self.league_sides: dict[str, deque[tuple[int, int]]] = defaultdict(
            lambda: deque(maxlen=team_counts.LEAGUE_GAMES)
        )
        self.league_aux: dict[str, deque[float]] = defaultdict(lambda: deque(maxlen=team_counts.LEAGUE_GAMES))
        self.teams: dict[int, Any] = defaultdict(team_counts._Team)

    def features(
        self,
        league: str,
        home: int,
        away: int,
        market: team_counts.MarketFeatures,
        min_aux_games: int = 0,
    ) -> dict[str, dict[str, float]] | None:
        """Com `min_aux_games` > 0, só prevê se a liga e os dois times já têm a variável auxiliar (ex.: xG)."""
        sides = self.league_sides[league]
        if len(sides) < team_counts.MIN_LEAGUE_GAMES:
            return None
        home_mean = sum(h for h, _ in sides) / len(sides)
        away_mean = sum(a for _, a in sides) / len(sides)
        per_team = (home_mean + away_mean) / 2
        aux = self.league_aux[league]
        aux_mean = sum(aux) / len(aux) / 2 if len(aux) >= team_counts.MIN_LEAGUE_GAMES else None
        if min_aux_games and (
            aux_mean is None
            or any(sum(h[2] is not None for h in self.teams[t].games) < min_aux_games for t in (home, away))
        ):
            return None
        out = {}
        for side in team_counts.SIDES:
            me, opp = (home, away) if side == "home" else (away, home)
            mean = home_mean if side == "home" else away_mean
            mine, theirs = self.teams[me], self.teams[opp]
            shrunk, ratio = team_counts._shrunk, team_counts._ratio
            x: dict[str, float] = {"league": float(np.log(max(mean, 0.05)))}
            x["for"] = ratio(shrunk([h[0] for h in mine.games], per_team, team_counts.PRIOR), per_team)
            x["opp_against"] = ratio(shrunk([h[1] for h in theirs.games], per_team, team_counts.PRIOR), per_team)
            if aux_mean:
                made = [h[2] for h in mine.games if h[2] is not None]
                drawn = [h[3] for h in theirs.games if h[3] is not None]
                x["aux"] = ratio(shrunk(made, aux_mean, team_counts.PRIOR), aux_mean)
                x["opp_aux_drawn"] = ratio(shrunk(drawn, aux_mean, team_counts.PRIOR), aux_mean)
            else:
                x["aux"] = x["opp_aux_drawn"] = 0.0
            venue_mine = mine.at_home if side == "home" else mine.away
            venue_theirs = theirs.away if side == "home" else theirs.at_home
            x["venue_for"] = ratio(shrunk([v[0] for v in venue_mine], mean, team_counts.VENUE_PRIOR), mean)
            x["venue_opp_against"] = ratio(shrunk([v[1] for v in venue_theirs], mean, team_counts.VENUE_PRIOR), mean)
            x["sup"] = market.sup if side == "home" else -market.sup
            x["open"] = market.open
            out[side] = x
        return out

    def add(
        self,
        league: str,
        home: int,
        away: int,
        home_n: int,
        away_n: int,
        home_aux: float | None,
        away_aux: float | None,
    ) -> None:
        self.league_sides[league].append((home_n, away_n))
        if home_aux is not None and away_aux is not None:
            self.league_aux[league].append(home_aux + away_aux)
        self.teams[home].games.append((home_n, away_n, home_aux, away_aux))
        self.teams[away].games.append((away_n, home_n, away_aux, home_aux))
        self.teams[home].at_home.append((home_n, away_n))
        self.teams[away].away.append((away_n, home_n))


def _market_features(info: MatchInfo) -> team_counts.MarketFeatures:
    book = info.pre_closing
    x12 = next((p for (b, m, _), p in book.items() if b == "market_avg" and m == "1x2"), None)
    ou = book.get(("market_avg", "ou", 2.5))
    return team_counts.market_features(x12, ou)


def _aux(stats: dict[str, float | None], side: str, aux: str = "shots_on") -> float | None:
    value = stats.get(f"{side}_{AUX_KEYS[aux]}")
    if value is None:
        return None
    return float(value) if aux == "xg" else int(value)


class TeamGoalsModel:
    """Prevê com o estado de antes do jogo; aprende com o resultado; reajusta a regressão a cada 28 dias."""

    def __init__(self, dispersion: bool = False, aux: str = "shots_on") -> None:
        if aux not in AUX_KEYS:
            raise ValueError(f"Variável auxiliar desconhecida: {aux}.")
        self.dispersion = dispersion
        self.aux = aux
        self.min_aux_games = MIN_XG_GAMES if aux == "xg" else 0
        self.alpha: dict[str, float] = {"home": 0.0, "away": 0.0}
        self.sigma = 0.0
        self.state = OnlineState()
        self.pending: dict[int, dict[str, dict[str, float]] | None] = {}
        self.rows: dict[str, list[list[float]]] = {"home": [], "away": []}
        self.targets: dict[str, list[float]] = {"home": [], "away": []}
        self.models: dict[str, Any] = {}
        self.fitted_at: datetime | None = None

    def _refit(self, moment: datetime) -> None:
        from sklearn.linear_model import PoissonRegressor  # pesado: só quando reajusta

        if len(self.targets["home"]) < MIN_TRAIN:
            return
        if self.fitted_at is not None and moment - self.fitted_at < REFIT_EVERY:
            return
        for side in team_counts.SIDES:
            self.models[side] = PoissonRegressor(alpha=1e-4, max_iter=800).fit(
                np.array(self.rows[side]), np.array(self.targets[side])
            )
        if self.dispersion:
            self._fit_dispersion()
        self.fitted_at = moment

    def _fit_dispersion(self) -> None:
        """α de cada lado e o fator comum, pelos momentos dos resíduos no treino (linhas do mesmo jogo alinhadas)."""
        mu = {s: self.models[s].predict(np.array(self.rows[s])) for s in team_counts.SIDES}
        y = {s: np.array(self.targets[s]) for s in team_counts.SIDES}
        for s in team_counts.SIDES:
            alpha = float(np.sum((y[s] - mu[s]) ** 2 - mu[s]) / np.sum(mu[s] ** 2))
            self.alpha[s] = min(max(alpha, 0.0), MAX_ALPHA)
        n = min(len(y["home"]), len(y["away"]))
        cov = float(np.sum((y["home"][:n] - mu["home"][:n]) * (y["away"][:n] - mu["away"][:n])))
        c = cov / float(np.sum(mu["home"][:n] * mu["away"][:n]))
        self.sigma = -float(np.sqrt(np.log1p(c))) if c > 0 else 0.0

    def predict(self, match: MatchInfo) -> Forecast | None:
        feats = self.state.features(
            match.league, match.home_team_id, match.away_team_id, _market_features(match), self.min_aux_games
        )
        self.pending[match.id] = feats
        self._refit(match.decision_utc)
        if feats is None or not self.models:
            return None
        lam = {
            side: float(self.models[side].predict(np.array([[feats[side][f] for f in team_counts.FEATURES]]))[0])
            for side in team_counts.SIDES
        }
        grid = grid_markets.matrix(
            lam["home"], self.alpha["home"], lam["away"], self.alpha["away"], self.sigma, GRID_SIZE
        )
        return Forecast(score_matrix=grid)

    def update(self, result: MatchResult) -> None:
        info = result.info
        feats = self.pending.pop(info.id, None)
        if feats is None:
            feats = self.state.features(
                info.league, info.home_team_id, info.away_team_id, _market_features(info), self.min_aux_games
            )
        if feats is not None:
            for side, n in (("home", result.home_goals), ("away", result.away_goals)):
                self.rows[side].append([feats[side][f] for f in team_counts.FEATURES])
                self.targets[side].append(float(n))
        self.state.add(
            info.league,
            info.home_team_id,
            info.away_team_id,
            result.home_goals,
            result.away_goals,
            _aux(result.stats, "home", self.aux),
            _aux(result.stats, "away", self.aux),
        )

    def describe(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            side: dict(zip(team_counts.FEATURES, (round(float(c), 4) for c in model.coef_), strict=True))
            for side, model in self.models.items()
        }
        if self.dispersion:
            out["dispersion"] = {
                "alpha": {k: round(v, 4) for k, v in self.alpha.items()},
                "sigma": round(self.sigma, 4),
            }
        return out
