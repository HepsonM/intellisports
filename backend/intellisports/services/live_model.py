"""Modelo ao vivo: probabilidades minuto a minuto com placar, tempo restante e expulsões (Fase 7).

1. **Antes do jogo:** a força de cada time vem do próprio mercado. As odds pré-jogo sem margem (1X2 e, se houver,
   mais/menos 2,5) são convertidas nas médias de gols λ do mandante e do visitante de um Poisson independente
   (mínimos quadrados). Sem odds, usa a média de gols da liga no nosso histórico.
2. **Durante o jogo:** os gols que ainda faltam seguem Poisson com λ × (tempo restante / 94 minutos). Cada expulsão
   multiplica o λ do time por 0,70 e o do adversário por 1,20 (hipótese inicial, da ordem do que a literatura
   descreve; a testar).
3. O resultado final é o placar atual mais os gols que faltam.

Sem vazamento: cada cálculo usa só o placar, o minuto e os cartões **até aquele minuto**. A pressão não entra: ela
ainda não provou que prevê gols. Este modelo não gera sinais nem apostas ao vivo nesta fase; ele mostra como o
mercado "deveria" se mover com o placar e o relógio.
"""

import functools
import math
from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.optimize import minimize

MATCH_MINUTES = 94.0  # 90 + acréscimos médios
RED_OWN = 0.70
RED_OPPONENT = 1.20
MAX_GOALS = 12
DEFAULT_LAMBDAS = (1.45, 1.15)


@dataclass(frozen=True)
class LiveProbabilities:
    minute: int
    home: float
    draw: float
    away: float
    over_2_5: float
    next_goal_home: float
    next_goal_away: float
    no_more_goals: float
    expected_home: float  # gols esperados no fim (atual + restante)
    expected_away: float


def _poisson(lam: float) -> np.ndarray:
    out = np.zeros(MAX_GOALS + 1)
    if lam <= 0:
        out[0] = 1.0
        return out
    for k in range(MAX_GOALS + 1):
        out[k] = math.exp(k * math.log(lam) - lam - math.lgamma(k + 1))
    return out


def _matrix(lh: float, la: float) -> np.ndarray:
    m: np.ndarray = np.outer(_poisson(lh), _poisson(la))
    total = float(m.sum())
    return m / total


def prematch_lambdas(
    p_home: float, p_draw: float, p_away: float, p_over_2_5: float | None = None
) -> tuple[float, float]:
    """λ do mandante e do visitante que melhor reproduzem as probabilidades do mercado (sem margem)."""

    def loss(x: np.ndarray) -> float:
        lh, la = float(np.exp(x[0])), float(np.exp(x[1]))
        m = _matrix(lh, la)
        home = float(np.tril(m, -1).sum())
        away = float(np.triu(m, 1).sum())
        draw = float(np.trace(m))
        err = (home - p_home) ** 2 + (draw - p_draw) ** 2 + (away - p_away) ** 2
        if p_over_2_5 is not None:
            totals = np.add.outer(np.arange(MAX_GOALS + 1), np.arange(MAX_GOALS + 1))
            err += (float(m[totals > 2.5].sum()) - p_over_2_5) ** 2
        return err

    start = np.log(np.array(DEFAULT_LAMBDAS))
    result = minimize(loss, start, method="Nelder-Mead", options={"xatol": 1e-6, "fatol": 1e-10, "maxiter": 2000})
    lh, la = np.exp(result.x)
    return float(lh), float(la)


def probabilities(
    lambda_home: float,
    lambda_away: float,
    minute: int,
    home_goals: int,
    away_goals: int,
    red_home: int = 0,
    red_away: int = 0,
    finished: bool = False,
) -> LiveProbabilities:
    remaining = 0.0 if finished else max(0.0, MATCH_MINUTES - min(minute, MATCH_MINUTES)) / MATCH_MINUTES
    lh = lambda_home * remaining * (RED_OWN**red_home) * (RED_OPPONENT**red_away)
    la = lambda_away * remaining * (RED_OWN**red_away) * (RED_OPPONENT**red_home)
    m = _matrix(lh, la)
    final_diff = np.subtract.outer(np.arange(MAX_GOALS + 1), np.arange(MAX_GOALS + 1)) + (home_goals - away_goals)
    totals = np.add.outer(np.arange(MAX_GOALS + 1), np.arange(MAX_GOALS + 1)) + home_goals + away_goals
    any_goal = 1.0 - math.exp(-(lh + la))
    share = lh / (lh + la) if lh + la > 0 else 0.5
    return LiveProbabilities(
        minute=minute,
        home=float(m[final_diff > 0].sum()),
        draw=float(m[final_diff == 0].sum()),
        away=float(m[final_diff < 0].sum()),
        over_2_5=float(m[totals > 2.5].sum()),
        next_goal_home=any_goal * share,
        next_goal_away=any_goal * (1 - share),
        no_more_goals=1.0 - any_goal,
        expected_home=home_goals + lh,
        expected_away=away_goals + la,
    )


def display_probabilities(
    lambda_home: float,
    lambda_away: float,
    status: str,
    minute: int,
    extra: int | None,
    home_goals: int,
    away_goals: int,
    red_home: int = 0,
    red_away: int = 0,
    finished: bool = False,
) -> LiveProbabilities:
    """Probabilidades das telas: o modelo v2 (ritmo por minuto, placar, expulsões) quando já foi ajustado; senão o v1.

    Os protocolos registrados continuam com `probabilities` (v1), que é parte do que foi congelado.
    """
    from intellisports.forecasting import live_goals

    params = _v2_params()
    if params is None or finished:
        return probabilities(lambda_home, lambda_away, minute, home_goals, away_goals, red_home, red_away, finished)
    start = live_goals.start_step(status, minute, extra)
    o = _v2_outlook(round(lambda_home, 4), round(lambda_away, 4), start, home_goals, away_goals, red_home, red_away)
    return LiveProbabilities(
        minute=minute,
        home=o.home,
        draw=o.draw,
        away=o.away,
        over_2_5=o.over_2_5,
        next_goal_home=o.next_goal_home,
        next_goal_away=o.next_goal_away,
        no_more_goals=o.no_more_goals,
        expected_home=o.expected_home,
        expected_away=o.expected_away,
    )


@functools.cache
def _v2_params() -> "Any":
    from intellisports.forecasting import live_goals

    return live_goals.Params.load()


@functools.lru_cache(maxsize=20_000)
def _v2_outlook(lh: float, la: float, start: int, hg: int, ag: int, rh: int, ra: int) -> "Any":
    """A tela ao vivo recalcula todas as fotos a cada atualização: as contas iguais saem da memória."""
    from intellisports.forecasting import live_goals

    return live_goals.outlook(_v2_params(), lh, la, start, hg, ag, rh, ra)


@functools.lru_cache(maxsize=20_000)
def _v2_window(lh: float, la: float, start: int, hg: int, ag: int, rh: int, ra: int, steps: int) -> tuple[float, float]:
    from intellisports.forecasting import live_goals

    return live_goals.window_goal_probabilities(_v2_params(), lh, la, start, steps, hg, ag, rh, ra)


GOAL_LIMIT_TARGETS = {"goals_limit_ft": "ft", "goals_limit_ht": "ht"}


def model_chance(
    target: str | None,
    side: str | None,
    line: float | None,
    lambda_home: float,
    lambda_away: float,
    status: str,
    minute: int,
    extra: int | None,
    home_goals: int,
    away_goals: int,
    red_home: int = 0,
    red_away: int = 0,
) -> float | None:
    """Chance do modelo ao vivo v2 para o mercado de um alerta (só registro, 30/12/2026: a regra continua decidindo
    pelas condições e pela odd, nunca por este número). Só os mercados de gols que o v2 sabe precificar: "mais um gol"
    até o fim ou até o intervalo (inclusive a linha principal quando ela é o placar + 0,5) e o próximo gol de um time.
    Escanteios, cartões e linhas de gols mais altas ficam vazios (None), assim como jogo sem o v2 ajustado."""
    from intellisports.forecasting import live_goals

    if target is None or _v2_params() is None:
        return None
    goals = home_goals + away_goals
    if target == "over_main" and line is not None and abs(line - (goals + 0.5)) < 1e-9:
        target = "goals_limit_ft"
    start = live_goals.start_step(status, minute, extra)
    lh, la = round(lambda_home, 4), round(lambda_away, 4)
    if target in GOAL_LIMIT_TARGETS:
        if target == "goals_limit_ht":
            if start >= live_goals.SECOND_HALF_START:
                return None
            end = live_goals.SECOND_HALF_START
        else:
            end = len(live_goals.STEPS)
        return live_goals.goal_until(_v2_params(), lh, la, start, end, home_goals, away_goals, red_home, red_away)
    if target == "next_goal_side" and side in ("home", "away"):
        o = _v2_outlook(lh, la, start, home_goals, away_goals, red_home, red_away)
        return float(o.next_goal_home if side == "home" else o.next_goal_away)
    return None


def display_window_goals(
    lambda_home: float,
    lambda_away: float,
    status: str,
    minute: int,
    extra: int | None,
    home_goals: int,
    away_goals: int,
    red_home: int = 0,
    red_away: int = 0,
    minutes: int = 10,
) -> tuple[float, float] | None:
    """Chance de cada time marcar nos próximos `minutes` minutos (modelo v2: placar, minuto, força dos times e
    expulsões; sem a pressão). Só para a tela (19/12/2026): o estudo "quando o gol tende a sair" usa a base congelada
    dele. None sem o v2 ajustado."""
    from intellisports.forecasting import live_goals

    if _v2_params() is None:
        return None
    start = live_goals.start_step(status, minute, extra)
    return _v2_window(
        round(lambda_home, 4), round(lambda_away, 4), start, home_goals, away_goals, red_home, red_away, minutes
    )
