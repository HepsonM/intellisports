"""Estatística contra o autoengano (regras 6 e 7 do CLAUDE.md).

- **Sharpe probabilístico (PSR):** probabilidade de o retorno médio por aposta, ajustado pelo risco, ser de fato
  positivo, dado o tamanho da amostra e a forma da distribuição (apostas têm caudas assimétricas).
- **Sharpe deflacionado (DSR, Bailey e López de Prado, 2014):** o mesmo, mas comparando com o **maior resultado que
  se esperaria só por sorte** entre N tentativas. Testar 50 variações e mostrar a melhor sem descontar isso é se
  enganar: alguma sempre parece boa.
- **Teste do CLV:** a média do CLV é positiva? Teste t de uma amostra, unilateral.
- **Intervalo do ROI:** bootstrap (reamostragem das apostas), com semente fixa para o resultado ser reprodutível.

Os Sharpes aqui são por aposta (retorno de cada aposta por unidade apostada), não anualizados.
"""

import math
from statistics import NormalDist

import numpy as np
from scipy import stats as scipy_stats

EULER_GAMMA = 0.5772156649015329
_NORMAL = NormalDist()
BOOTSTRAP_SAMPLES = 2000
BOOTSTRAP_SEED = 20261122
BOOTSTRAP_BATCH = 100


def normal_cdf(value: float) -> float:
    return _NORMAL.cdf(value)


def sharpe(returns: np.ndarray) -> float | None:
    if len(returns) < 2:
        return None
    std = float(returns.std(ddof=1))
    return float(returns.mean()) / std if std > 0 else None


def probabilistic_sharpe(returns: np.ndarray, reference: float = 0.0) -> float | None:
    """P(Sharpe verdadeiro > `reference`). 0,95 ou mais é evidência forte."""
    n = len(returns)
    estimate = sharpe(returns)
    if estimate is None or n < 3:
        return None
    centered = returns - returns.mean()
    std = returns.std()
    skew = float((centered**3).mean() / std**3)
    kurtosis = float((centered**4).mean() / std**4)  # curtose "cheia" (normal = 3)
    variance = 1 - skew * estimate + (kurtosis - 1) / 4 * estimate**2
    if variance <= 0 or not math.isfinite(variance):
        return None
    return _NORMAL.cdf((estimate - reference) * math.sqrt(n - 1) / math.sqrt(variance))


def expected_max_sharpe(trials: int, sharpe_variance: float) -> float:
    """Maior Sharpe esperado entre `trials` tentativas sem vantagem nenhuma (só sorte)."""
    if trials <= 1 or sharpe_variance <= 0:
        return 0.0
    first = (1 - EULER_GAMMA) * _NORMAL.inv_cdf(1 - 1 / trials)
    second = EULER_GAMMA * _NORMAL.inv_cdf(1 - 1 / (trials * math.e))
    return math.sqrt(sharpe_variance) * (first + second)


def deflated_sharpe(returns: np.ndarray, trials: int, sharpe_variance: float | None = None) -> float | None:
    """PSR contra o maior Sharpe esperado por sorte entre `trials` tentativas.

    Sem a variância dos Sharpes das outras tentativas, usa a variância de amostragem do Sharpe sem vantagem, 1/T
    (T = número de apostas): é o espalhamento que a sorte sozinha produz.
    """
    variance = sharpe_variance if sharpe_variance and sharpe_variance > 0 else 1.0 / max(len(returns), 1)
    return probabilistic_sharpe(returns, expected_max_sharpe(trials, variance))


def mean_test(values: np.ndarray) -> tuple[float, float] | None:
    """(estatística t, p unilateral para média > 0)."""
    if len(values) < 3 or float(values.std(ddof=1)) == 0:
        return None
    result = scipy_stats.ttest_1samp(values, 0.0, alternative="greater")
    return float(result.statistic), float(result.pvalue)


def bootstrap_ratio_ci(
    numerator: np.ndarray, denominator: np.ndarray, level: float = 0.95
) -> tuple[float, float] | None:
    """Intervalo de confiança de soma(numerador) / soma(denominador), reamostrando as apostas (ex.: ROI)."""
    n = len(numerator)
    if n < 10:
        return None
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    # Em lotes: 2.000 reamostragens de 14 mil apostas de uma vez ocupavam ~700 MB e derrubaram o container.
    ratios = np.empty(BOOTSTRAP_SAMPLES)
    for start in range(0, BOOTSTRAP_SAMPLES, BOOTSTRAP_BATCH):
        size = min(BOOTSTRAP_BATCH, BOOTSTRAP_SAMPLES - start)
        indexes = rng.integers(0, n, size=(size, n))
        ratios[start : start + size] = numerator[indexes].sum(axis=1) / denominator[indexes].sum(axis=1)
    tail = (1 - level) / 2
    return float(np.quantile(ratios, tail)), float(np.quantile(ratios, 1 - tail))


def paired_difference(values: np.ndarray, level: float = 0.95) -> tuple[float, float, float] | None:
    """Média de uma diferença pareada (ex.: log loss do modelo − do mercado, jogo a jogo) e seu intervalo normal."""
    n = len(values)
    if n < 10:
        return None
    mean = float(values.mean())
    half = _NORMAL.inv_cdf(1 - (1 - level) / 2) * float(values.std(ddof=1)) / math.sqrt(n)
    return mean, mean - half, mean + half
