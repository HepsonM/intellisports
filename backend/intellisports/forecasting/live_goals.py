"""Modelo ao vivo v2: ritmo de gols por faixa de minuto, efeito do placar e expulsões, estimados no histórico.

O v1 (`services/live_model.py`) supõe que os gols saem no mesmo ritmo do 1º ao 94º minuto e que o placar não muda o
jogo. Na prática, sai mais gol no fim de cada tempo e nos acréscimos, e quem está perdendo ataca mais. O v1 continua
intocado porque os protocolos registrados (pressão v1 e v2) o usam nas contas.

Intensidade de gols de um time num minuto do relógio:

    taxa = (λ do time / 90) × exp(faixa do minuto) × exp(placar visto pelo time, por período) × exp(expulsões)

- λ do time: gols esperados no jogo, pelas odds pré-jogo sem margem (o mesmo do v1);
- faixa: 1–15, 16–30, 31–45, acréscimos do 1º tempo, 46–60, 61–75, 76–90, acréscimos do 2º tempo (nos acréscimos,
  o coeficiente é o total de gols esperado no trecho todo, porque a duração real não vem nos dados);
- placar: perdendo por 2+, perdendo por 1, ganhando por 1, ganhando por 2+ (empate é a base), separado em 1º tempo,
  2º tempo até os 75 e depois dos 75;
- expulsões: do próprio time e do adversário.

Ajuste: regressão de Poisson em células agregadas (exposição somada como offset), só com jogos de temporadas de
ajuste. As probabilidades saem de uma conta minuto a minuto (programação dinâmica) sobre os placares possíveis.
"""

import json
import math
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

PARAMS_FILE = Path(__file__).with_name("live_goals_params.json")
BUCKETS = ["1-15", "16-30", "31-45", "45+", "46-60", "61-75", "76-90", "90+"]
STATES = ["-2", "-1", "+1", "+2"]  # empate é a base
PERIODS = ["1T", "2T-75", "2T-90"]
MAX_ADD = 10  # gols a mais de cada time no resto do jogo
STOPPAGE_SUBSTEPS = 4
GOAL_DETAILS = {"Normal Goal", "Penalty", "Own Goal"}


# --- relógio ---------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Step:
    """Um passo do relógio: um minuto, ou um pedaço dos acréscimos (exposição em "trechos de acréscimo")."""

    index: int  # posição na linha do tempo
    bucket: int
    period: int
    exposure: float  # minutos (ou fração do trecho de acréscimos)
    stoppage: bool


def _steps() -> list[Step]:
    out: list[Step] = []

    def add(bucket: int, period: int, exposure: float, stoppage: bool) -> None:
        out.append(Step(len(out), bucket, period, exposure, stoppage))

    for m in range(1, 46):
        add(0 if m <= 15 else 1 if m <= 30 else 2, 0, 1.0, False)
    for _ in range(STOPPAGE_SUBSTEPS):
        add(3, 0, 1.0 / STOPPAGE_SUBSTEPS, True)
    for m in range(46, 91):
        add(4 if m <= 60 else 5 if m <= 75 else 6, 1 if m <= 75 else 2, 1.0, False)
    for _ in range(STOPPAGE_SUBSTEPS):
        add(7, 2, 1.0 / STOPPAGE_SUBSTEPS, True)
    return out


STEPS = _steps()
FIRST_HALF_STOPPAGE = 45  # índice do primeiro passo dos acréscimos do 1º tempo
SECOND_HALF_START = 45 + STOPPAGE_SUBSTEPS
SECOND_HALF_STOPPAGE = SECOND_HALF_START + 45


def step_of(minute: int, extra: int) -> int:
    """Passo em que um lance do minuto `minute` (+`extra`) aconteceu. Minutos além de 90 (prorrogação) caem no fim."""
    if minute <= 45:
        if extra > 0 and minute == 45:
            return FIRST_HALF_STOPPAGE + min(STOPPAGE_SUBSTEPS - 1, (extra - 1) * STOPPAGE_SUBSTEPS // 5)
        return max(0, minute - 1)
    if minute <= 90 and not (minute == 90 and extra > 0):
        return SECOND_HALF_START + minute - 46
    return SECOND_HALF_STOPPAGE + min(STOPPAGE_SUBSTEPS - 1, (max(extra, 1) - 1) * STOPPAGE_SUBSTEPS // 7)


def start_step(status: str, minute: int, extra: int | None) -> int:
    """Primeiro passo ainda por jogar, dado o que a foto ao vivo mostra (minuto corrido e status)."""
    if status == "HT":
        return SECOND_HALF_START
    if extra and minute == 45 and status == "1H":
        return FIRST_HALF_STOPPAGE + STOPPAGE_SUBSTEPS // 2  # metade dos acréscimos já passou (a duração é incerta)
    if extra and minute >= 90:
        return SECOND_HALF_STOPPAGE + STOPPAGE_SUBSTEPS // 2
    if status == "1H" or minute < 45:
        return min(minute, FIRST_HALF_STOPPAGE)
    if minute <= 45:
        return SECOND_HALF_START
    return min(SECOND_HALF_START + minute - 45, SECOND_HALF_STOPPAGE)


# --- parâmetros ------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Params:
    bucket: list[float]  # log da taxa relativa, por faixa
    state: list[list[float]]  # [período][estado]
    red_own: float
    red_opp: float

    @classmethod
    def load(cls, path: Path = PARAMS_FILE) -> "Params | None":
        if not path.exists():
            return None
        raw = json.loads(path.read_text(encoding="utf-8"))
        return cls(raw["bucket"], raw["state"], raw["red_own"], raw["red_opp"])

    def to_json(self, extra: dict[str, Any]) -> str:
        body = {"bucket": self.bucket, "state": self.state, "red_own": self.red_own, "red_opp": self.red_opp, **extra}
        return json.dumps(body, ensure_ascii=False, indent=2)


def state_index(diff: int) -> int | None:
    """Placar visto pelo time: None = empate (base)."""
    if diff == 0:
        return None
    return 0 if diff <= -2 else 1 if diff == -1 else 2 if diff == 1 else 3


def _state_matrix(p: Params, period: int, current_diff: np.ndarray) -> np.ndarray:
    """exp(efeito do placar) para cada célula da grade, do ponto de vista do mandante (diff) ou do visitante (−diff)."""
    effects = np.array([0.0, *p.state[period]])  # 0 = empate
    idx = np.where(current_diff == 0, 0, np.where(current_diff <= -2, 1, np.where(current_diff == -1, 2,
                   np.where(current_diff == 1, 3, 4))))  # fmt: skip
    out: np.ndarray = np.exp(effects[idx])
    return out


# --- probabilidades ao vivo ------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class LiveOutlook:
    home: float
    draw: float
    away: float
    over_2_5: float
    next_goal_home: float
    next_goal_away: float
    no_more_goals: float
    expected_home: float
    expected_away: float


def outlook(
    p: Params,
    lambda_home: float,
    lambda_away: float,
    start: int,
    home_goals: int,
    away_goals: int,
    red_home: int = 0,
    red_away: int = 0,
) -> LiveOutlook:
    """Distribuição do placar final a partir do passo `start`, minuto a minuto (o placar muda o ritmo)."""
    size = MAX_ADD + 1
    grid = np.zeros((size, size))
    grid[0, 0] = 1.0
    add = np.arange(size)
    diff = (home_goals - away_goals) + np.subtract.outer(add, add)
    reds_h = math.exp(p.red_own * red_home + p.red_opp * red_away)
    reds_a = math.exp(p.red_own * red_away + p.red_opp * red_home)
    first_home = first_away = 0.0
    for step in STEPS[start:]:
        # Nos acréscimos a exposição é a fração do trecho; o coeficiente já é "gols do trecho inteiro / (λ/90)".
        base = math.exp(p.bucket[step.bucket]) * step.exposure / 90.0
        rate_h = lambda_home * base * reds_h * _state_matrix(p, step.period, diff)
        rate_a = lambda_away * base * reds_a * _state_matrix(p, step.period, -diff)
        # Até 2 gols de cada time por passo (Poisson do passo); 3 ou mais num minuto é desprezível.
        eh, ea = np.exp(-rate_h), np.exp(-rate_a)
        home_k = [eh, eh * rate_h, eh * rate_h**2 / 2]
        away_k = [ea, ea * rate_a, ea * rate_a**2 / 2]
        # Primeiro gol daqui para frente: só a célula "nenhum gol ainda" (0, 0) importa.
        rh0, ra0 = float(rate_h[0, 0]), float(rate_a[0, 0])
        if rh0 + ra0 > 0:
            scored = grid[0, 0] * (1.0 - math.exp(-(rh0 + ra0)))
            first_home += scored * rh0 / (rh0 + ra0)
            first_away += scored * ra0 / (rh0 + ra0)
        new = np.zeros_like(grid)
        for kh in range(3):
            for ka in range(3):
                moved = grid * home_k[kh] * away_k[ka]
                new[kh:, ka:] += moved[: size - kh, : size - ka]
        grid = new
    no_goal = float(grid[0, 0])  # antes de normalizar: mesma escala do primeiro gol
    grid /= grid.sum()
    totals = home_goals + away_goals + np.add.outer(add, add)
    return LiveOutlook(
        home=float(grid[diff > 0].sum()),
        draw=float(grid[diff == 0].sum()),
        away=float(grid[diff < 0].sum()),
        over_2_5=float(grid[totals > 2.5].sum()),
        next_goal_home=float(first_home),
        next_goal_away=float(first_away),
        no_more_goals=no_goal,
        expected_home=home_goals + float((grid.sum(axis=1) * add).sum()),
        expected_away=away_goals + float((grid.sum(axis=0) * add).sum()),
    )


# --- ajuste no histórico ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class GameEvents:
    """Um jogo do histórico: força pré-jogo e os lances que mudam o ritmo (gols e expulsões), em passos do relógio."""

    lambda_home: float
    lambda_away: float
    goals: list[tuple[int, str]]  # (passo, lado)
    reds: list[tuple[int, str]]


def cells(games: Iterable[GameEvents]) -> dict[tuple[int, int, int, int, int], list[float]]:
    """Células (faixa, período, estado, expulsões próprias, do adversário) → [gols, exposição × λ/90].

    O estado e as expulsões valem no começo do passo; o gol do passo conta para o estado só no passo seguinte.
    """
    out: dict[tuple[int, int, int, int, int], list[float]] = {}
    for g in games:
        goals_at: dict[int, list[str]] = {}
        for at, side in g.goals:
            goals_at.setdefault(at, []).append(side)
        reds_at: dict[int, list[str]] = {}
        for at, side in g.reds:
            reds_at.setdefault(at, []).append(side)
        score = {"home": 0, "away": 0}
        reds = {"home": 0, "away": 0}
        for step in STEPS:
            unit = step.exposure / 90.0
            for side, other, lam in (("home", "away", g.lambda_home), ("away", "home", g.lambda_away)):
                s = state_index(score[side] - score[other])
                key = (step.bucket, step.period, -1 if s is None else s, min(reds[side], 2), min(reds[other], 2))
                cell = out.setdefault(key, [0.0, 0.0])
                cell[0] += goals_at.get(step.index, []).count(side)
                cell[1] += lam * unit
            for side in goals_at.get(step.index, []):
                score[side] += 1
            for side in reds_at.get(step.index, []):
                reds[side] += 1
    return out


def fit(games: Iterable[GameEvents]) -> tuple[Params, dict[str, Any]]:
    from sklearn.linear_model import PoissonRegressor

    data = cells(games)
    keys = [k for k in data if data[k][1] > 0]
    x = np.zeros((len(keys), len(BUCKETS) + len(PERIODS) * len(STATES) + 2))
    for row, (bucket, period, state, red_own, red_opp) in enumerate(keys):
        x[row, bucket] = 1.0
        if state >= 0:
            x[row, len(BUCKETS) + period * len(STATES) + state] = 1.0
        x[row, -2], x[row, -1] = red_own, red_opp
    y = np.array([data[k][0] for k in keys])
    exposure = np.array([data[k][1] for k in keys])
    # Poisson com offset = Poisson da taxa (gols / exposição) com peso igual à exposição. Sem regularização.
    model = PoissonRegressor(alpha=0.0, fit_intercept=False, max_iter=1000, tol=1e-8)
    model.fit(x, y / exposure, sample_weight=exposure)
    beta = [float(b) for b in model.coef_]
    n_states = len(STATES)
    params = Params(
        bucket=beta[: len(BUCKETS)],
        state=[beta[len(BUCKETS) + p * n_states : len(BUCKETS) + (p + 1) * n_states] for p in range(len(PERIODS))],
        red_own=beta[-2],
        red_opp=beta[-1],
    )
    return params, {"goals": float(y.sum()), "cells": len(keys)}


def goal_until(
    p: Params,
    lambda_home: float,
    lambda_away: float,
    start: int,
    end: int,
    home_goals: int,
    away_goals: int,
    red_home: int = 0,
    red_away: int = 0,
) -> float:
    """Chance de sair ao menos um gol do passo `start` até `end` (exclusivo). Sem gol o placar não muda, então a chance
    de nenhum gol é exp(−soma das taxas dos dois times no placar atual): a mesma conta de `outlook`."""
    diff = np.array(home_goals - away_goals)
    reds_h = math.exp(p.red_own * red_home + p.red_opp * red_away)
    reds_a = math.exp(p.red_own * red_away + p.red_opp * red_home)
    total = 0.0
    for step in STEPS[start:end]:
        base = math.exp(p.bucket[step.bucket]) * step.exposure / 90.0
        total += lambda_home * base * reds_h * float(_state_matrix(p, step.period, diff))
        total += lambda_away * base * reds_a * float(_state_matrix(p, step.period, -diff))
    return 1.0 - math.exp(-total)


def window_goal_probabilities(
    p: Params,
    lambda_home: float,
    lambda_away: float,
    start: int,
    steps: int,
    home_goals: int,
    away_goals: int,
    red_home: int = 0,
    red_away: int = 0,
) -> tuple[float, float]:
    """Chance de o mandante e de o visitante marcarem ao menos um gol nos próximos `steps` passos (ex.: 10 minutos)."""
    size = 4  # até 3 gols de cada lado numa janela curta; o resto é desprezível
    grid = np.zeros((size, size))
    grid[0, 0] = 1.0
    add = np.arange(size)
    diff = (home_goals - away_goals) + np.subtract.outer(add, add)
    reds_h = math.exp(p.red_own * red_home + p.red_opp * red_away)
    reds_a = math.exp(p.red_own * red_away + p.red_opp * red_home)
    for step in STEPS[start : start + steps]:
        base = math.exp(p.bucket[step.bucket]) * step.exposure / 90.0
        rate_h = lambda_home * base * reds_h * _state_matrix(p, step.period, diff)
        rate_a = lambda_away * base * reds_a * _state_matrix(p, step.period, -diff)
        eh, ea = np.exp(-rate_h), np.exp(-rate_a)
        new = np.zeros_like(grid)
        for kh, ph in enumerate((eh, eh * rate_h)):
            for ka, pa in enumerate((ea, ea * rate_a)):
                moved = grid * ph * pa
                new[kh:, ka:] += moved[: size - kh, : size - ka]
        grid = new
    total = float(grid.sum())
    return 1.0 - float(grid[0, :].sum()) / total, 1.0 - float(grid[:, 0].sum()) / total
