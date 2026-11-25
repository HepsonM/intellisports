"""Meta-modelo "modelo + mercado combinados" (Fase 8): regressão logística sobre o mercado e os nossos modelos.

Ideia: o mercado sem margem já é quase imbatível (Fase 4). Em vez de competir com ele, o meta-modelo **parte dele** e
aprende quanto as discordâncias do Elo e do Dixon-Coles ajudam a corrigi-lo.

Entradas no momento da decisão (sexta ou terça), sem nada do futuro:
- 1X2: ln(P_casa / P_empate) e ln(P_fora / P_empate) do mercado (média das casas, sem margem), mais as diferenças
  das mesmas razões no Elo e no Dixon-Coles em relação ao mercado;
- mais/menos 2,5: logit(P_mais) do mercado e a diferença do Dixon-Coles.

Saída: regressão logística (multinomial no 1X2, binária no mais/menos) com regularização L2 (C fixo no pré-registro).
Se as discordâncias não ajudarem, os coeficientes delas vão a zero e o meta-modelo vira o próprio mercado (e não
aposta). Treino walk-forward: só jogos já revelados entram, refeito a cada `refit_every` jogos novos, a partir de
`min_train` jogos. As probabilidades saem calibradas pela própria regressão; a curva de calibração do Avaliador
confere.
"""

import math
from typing import Any

import numpy as np
from sklearn.linear_model import LogisticRegression

from intellisports.evaluation.dataset import MatchInfo, MatchResult
from intellisports.evaluation.forecast import Forecast
from intellisports.forecasting.dixon_coles import DixonColesModel
from intellisports.forecasting.elo import EloModel
from intellisports.services.odds_math import fair_probabilities

_EPS = 1e-4
MARKET_BOOK = "market_avg"
FEATURES_1X2 = (
    "mercado: casa/empate",
    "mercado: fora/empate",
    "Elo − mercado: casa/empate",
    "Elo − mercado: fora/empate",
    "Dixon-Coles − mercado: casa/empate",
    "Dixon-Coles − mercado: fora/empate",
)
FEATURES_OU = ("mercado: logit mais de 2,5", "Dixon-Coles − mercado: logit mais de 2,5")
CLASSES_1X2 = ("away", "draw", "home")


def _clip(p: float) -> float:
    return min(1 - _EPS, max(_EPS, p))


def _logit(p: float) -> float:
    p = _clip(p)
    return math.log(p / (1 - p))


def _ratios(home: float, draw: float, away: float) -> tuple[float, float]:
    home, draw, away = _clip(home), _clip(draw), _clip(away)
    return math.log(home / draw), math.log(away / draw)


class MetaModel:
    def __init__(self, C: float = 1.0, refit_every: int = 200, min_train: int = 1500) -> None:  # noqa: N803
        self.C = C
        self.refit_every = refit_every
        self.min_train = min_train
        self.elo = EloModel()
        self.dc = DixonColesModel()
        self.pending: dict[int, tuple[list[float] | None, list[float] | None]] = {}
        self.x_1x2: list[list[float]] = []
        self.y_1x2: list[int] = []
        self.x_ou: list[list[float]] = []
        self.y_ou: list[int] = []
        self.model_1x2: LogisticRegression | None = None
        self.model_ou: LogisticRegression | None = None
        self.since_fit = 0
        self.fits = 0
        self._last_dc: Forecast | None = None

    # --- features ---------------------------------------------------------------------------------------------

    def _features(self, match: MatchInfo) -> tuple[list[float] | None, list[float] | None]:
        prices = match.pre_closing.get((MARKET_BOOK, "1x2", 0.0))
        f1x2: list[float] | None = None
        if prices and set(prices) == {"home", "draw", "away"}:
            mh, md, ma = fair_probabilities([prices["home"], prices["draw"], prices["away"]])
            m_h, m_a = _ratios(mh, md, ma)
            row = [m_h, m_a]
            elo = self.elo.predict(match)
            dc = self.dc.predict(match)
            for forecast in (elo, dc):
                probs = forecast.one_x_two() if forecast else None
                if probs is None:
                    row += [0.0, 0.0]
                else:
                    f_h, f_a = _ratios(probs[0], probs[1], probs[2])
                    row += [f_h - m_h, f_a - m_a]
            f1x2 = row
            self._last_dc = dc
        else:
            self._last_dc = None
        totals = match.pre_closing.get((MARKET_BOOK, "ou", 2.5))
        fou: list[float] | None = None
        if totals and set(totals) == {"over", "under"}:
            m_over = fair_probabilities([totals["over"], totals["under"]])[0]
            dc_over = self._last_dc.probability("ou", 2.5, "over") if self._last_dc is not None else None
            fou = [_logit(m_over), (_logit(dc_over) - _logit(m_over)) if dc_over is not None else 0.0]
        return f1x2, fou

    # --- protocolo do motor -----------------------------------------------------------------------------------

    def predict(self, match: MatchInfo) -> Forecast | None:
        f1x2, fou = self._features(match)
        self.pending[match.id] = (f1x2, fou)
        probabilities: dict[tuple[str, float], dict[str, float]] = {}
        if f1x2 is not None and self.model_1x2 is not None:
            raw = self.model_1x2.predict_proba(np.array([f1x2]))[0]
            by_class = {CLASSES_1X2[int(c)]: float(p) for c, p in zip(self.model_1x2.classes_, raw, strict=True)}
            if set(by_class) == set(CLASSES_1X2):
                total = sum(by_class.values())
                probabilities[("1x2", 0.0)] = {k: v / total for k, v in by_class.items()}
        if fou is not None and self.model_ou is not None:
            over = float(self.model_ou.predict_proba(np.array([fou]))[0][1])
            probabilities[("ou", 2.5)] = {"over": over, "under": 1 - over}
        return Forecast(probabilities=probabilities) if probabilities else None

    def update(self, result: MatchResult) -> None:
        self.elo.update(result)
        self.dc.update(result)
        f1x2, fou = self.pending.pop(result.info.id, (None, None))
        hg, ag = result.home_goals, result.away_goals
        if f1x2 is not None:
            self.x_1x2.append(f1x2)
            self.y_1x2.append(2 if hg > ag else 1 if hg == ag else 0)
        if fou is not None:
            self.x_ou.append(fou)
            self.y_ou.append(1 if hg + ag > 2.5 else 0)
        self.since_fit += 1
        if len(self.y_1x2) >= self.min_train and (self.model_1x2 is None or self.since_fit >= self.refit_every):
            self._fit()

    def _fit(self) -> None:
        self.model_1x2 = LogisticRegression(C=self.C, max_iter=2000).fit(np.array(self.x_1x2), np.array(self.y_1x2))
        if len(self.y_ou) >= self.min_train and len(set(self.y_ou)) == 2:
            self.model_ou = LogisticRegression(C=self.C, max_iter=2000).fit(np.array(self.x_ou), np.array(self.y_ou))
        self.since_fit = 0
        self.fits += 1

    # --- explicação -------------------------------------------------------------------------------------------

    def describe(self) -> dict[str, Any]:
        """Coeficientes do último ajuste: quanto cada entrada move a probabilidade (log-odds)."""
        result: dict[str, Any] = {"name": "meta_logit", "fits": self.fits, "train_1x2": len(self.y_1x2)}
        if self.model_1x2 is not None:
            result["coefficients_1x2"] = {
                CLASSES_1X2[int(c)]: dict(zip(FEATURES_1X2, map(float, row), strict=True))
                for c, row in zip(self.model_1x2.classes_, self.model_1x2.coef_, strict=True)
            }
        if self.model_ou is not None:
            result["coefficients_ou"] = dict(zip(FEATURES_OU, map(float, self.model_ou.coef_[0]), strict=True))
        return result
