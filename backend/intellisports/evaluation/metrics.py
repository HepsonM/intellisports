"""Relatório de um teste: qualidade das probabilidades, apostas, CLV por referência, significância e veredito.

O baseline é o próprio mercado (regra 6): as probabilidades do modelo são comparadas, jogo a jogo, com as do
mercado sem margem no momento da decisão (média do pré-fechamento) e no fechamento (Pinnacle). O CLV de cada aposta
é medido contra três referências de fechamento, sempre separadas: Pinnacle, Betfair Exchange e média do mercado.
"""

import math
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import numpy as np

from intellisports.evaluation import stats
from intellisports.evaluation.dataset import EvalMatch, OddsBook
from intellisports.evaluation.engine import Bet, EngineResult
from intellisports.evaluation.forecast import Forecast
from intellisports.evaluation.settlement import SELECTIONS
from intellisports.services.odds_math import DevigMethod, fair_probabilities

CLV_REFERENCES = ("pinnacle", "betfair_exchange", "market_avg")
BENCHMARKS = {
    "pre_closing_market_avg": ("pre_closing", "market_avg"),
    "closing_pinnacle": ("closing", "pinnacle"),
}
ODDS_BANDS = ((1.40, 1.80), (1.80, 2.30), (2.30, 3.20), (3.20, 5.01))
CALIBRATION_BINS = 10
MAX_CURVE_POINTS = 400
_EPS = 1e-12


@dataclass(frozen=True)
class Criteria:
    """Critérios de aprovação, gravados no pré-registro. Só podem ser apertados, nunca afrouxados."""

    min_bets: int = 300
    clv_reference: str = "pinnacle"
    clv_max_p: float = 0.05
    min_dsr: float = 0.95
    min_positive_seasons: float = 0.6
    # "clv" (padrão): CLV positivo contra a referência. "closing_edge": só para apostas no próprio fechamento, onde o
    # CLV é a margem por construção; exige vencer mais do que o fechamento da referência previa.
    primary: str = "clv"


def _fair(book: OddsBook, bookmaker: str, market: str, line: float, method: DevigMethod) -> dict[str, float] | None:
    prices = book.get((bookmaker, market, line))
    if not prices or set(prices) != set(SELECTIONS[market]):
        return None
    selections = list(SELECTIONS[market])
    try:
        fair = fair_probabilities([prices[s] for s in selections], method)
    except ValueError:
        return None
    return dict(zip(selections, fair, strict=True))


def _benchmark(match: EvalMatch, name: str, market: str, line: float, method: DevigMethod) -> dict[str, float] | None:
    phase, bookmaker = BENCHMARKS[name]
    book = match.info.pre_closing if phase == "pre_closing" else match.closing
    return _fair(book, bookmaker, market, line, method)


def _scores(probs: dict[str, float], outcome: str) -> tuple[float, float]:
    """(log loss, Brier) de uma previsão de mercado, dado o resultado."""
    log_loss = -math.log(max(probs[outcome], _EPS))
    brier = sum((p - (1.0 if s == outcome else 0.0)) ** 2 for s, p in probs.items())
    return log_loss, brier


def _outcome(market: str, home: int, away: int) -> str | None:
    if market == "1x2":
        return "home" if home > away else "away" if away > home else "draw"
    if market == "ou":
        return "over" if home + away > 2.5 else "under"
    return None


def _model_probs(forecast: Forecast | None, market: str, line: float) -> dict[str, float] | None:
    if forecast is None:
        return None
    values = {s: forecast.probability(market, line, s) for s in SELECTIONS[market]}
    if any(v is None for v in values.values()):
        return None
    total = sum(v or 0.0 for v in values.values())
    return {s: (v or 0.0) / total for s, v in values.items()} if total > 0 else None


def forecast_quality(
    predictions: list[tuple[EvalMatch, Forecast | None]], method: DevigMethod
) -> dict[str, dict[str, Any]]:
    """Log loss, Brier e calibração do modelo, comparados com o mercado sem margem nos mesmos jogos."""
    report: dict[str, dict[str, Any]] = {}
    for market, line in (("1x2", 0.0), ("ou", 2.5)):
        rows = []
        for match, forecast in predictions:
            probs = _model_probs(forecast, market, line)
            outcome = _outcome(market, match.result.home_goals, match.result.away_goals)
            if probs is None or outcome is None:
                continue
            rows.append((match, probs, outcome))
        if not rows:
            continue
        model_scores = np.array([_scores(p, o) for _, p, o in rows])
        section: dict[str, Any] = {
            "n": len(rows),
            "model": {"log_loss": float(model_scores[:, 0].mean()), "brier": float(model_scores[:, 1].mean())},
            "benchmarks": {},
            "calibration": _calibration([(p, o) for _, p, o in rows]),
        }
        for name in BENCHMARKS:
            paired = []
            for (match, _probs, outcome), (ll, brier) in zip(rows, model_scores, strict=True):
                bench = _benchmark(match, name, market, line, method)
                if bench is not None:
                    paired.append((ll, brier, *_scores(bench, outcome)))
            if len(paired) < 10:
                continue
            values = np.array(paired)
            diff = stats.paired_difference(values[:, 0] - values[:, 2])
            section["benchmarks"][name] = {
                "n": len(paired),
                "model_log_loss": float(values[:, 0].mean()),
                "log_loss": float(values[:, 2].mean()),
                "model_brier": float(values[:, 1].mean()),
                "brier": float(values[:, 3].mean()),
                # Negativo = o modelo erra menos que o mercado.
                "log_loss_diff": list(diff) if diff else None,
            }
        report[market] = section
    return report


def _calibration(rows: list[tuple[dict[str, float], str]]) -> list[dict[str, float]]:
    """Faixas de probabilidade prevista × frequência observada, juntando todas as seleções."""
    bins: list[list[tuple[float, float]]] = [[] for _ in range(CALIBRATION_BINS)]
    for probs, outcome in rows:
        for selection, p in probs.items():
            index = min(int(p * CALIBRATION_BINS), CALIBRATION_BINS - 1)
            bins[index].append((p, 1.0 if selection == outcome else 0.0))
    return [
        {
            "low": i / CALIBRATION_BINS,
            "high": (i + 1) / CALIBRATION_BINS,
            "n": len(items),
            "predicted": float(np.mean([p for p, _ in items])),
            "observed": float(np.mean([y for _, y in items])),
        }
        for i, items in enumerate(bins)
        if items
    ]


def bet_clv(bet: Bet, reference: str, method: DevigMethod) -> float | None:
    """CLV = odd apostada / odd justa de fechamento da referência − 1. None se a referência não tem aquela linha."""
    d = bet.decision
    fair = _fair(bet.match.closing, reference, d.market, d.line, method)
    if fair is None or fair[d.selection] <= 0:
        return None
    return d.odd * fair[d.selection] - 1.0


def closing_edge(bets: Iterable[Bet], reference: str, method: DevigMethod) -> dict[str, Any] | None:
    """As seleções apostadas venceram mais do que o fechamento da referência (sem margem) previa?

    Para apostas feitas no próprio fechamento, o CLV é a margem por construção; a pergunta certa é esta. Só mercados
    sem devolução (1X2 e mais/menos 2,5). Teste unilateral pela soma de Bernoullis com probabilidades diferentes em
    cada jogo (aproximação normal): z = (vitórias − soma das probabilidades) / raiz(soma de p × (1 − p)).
    """
    probabilities, wins = [], []
    for bet in bets:
        d = bet.decision
        if d.market not in ("1x2", "ou") or (d.market == "ou" and d.line != 2.5):
            continue
        fair = _fair(bet.match.closing, reference, d.market, d.line, method)
        if fair is None:
            continue
        probabilities.append(fair[d.selection])
        wins.append(1.0 if bet.profit > 0 else 0.0)
    if len(probabilities) < 10:
        return None
    p, y = np.array(probabilities), np.array(wins)
    variance = float((p * (1 - p)).sum())
    z = float((y.sum() - p.sum()) / math.sqrt(variance)) if variance > 0 else 0.0
    return {
        "n": len(p),
        "expected": float(p.mean()),
        "observed": float(y.mean()),
        "z": z,
        "p": 1 - stats.normal_cdf(z),
    }


def _group(bets: list[Bet], key: Callable[[Bet], str], method: DevigMethod) -> list[dict[str, Any]]:
    groups: dict[str, list[Bet]] = defaultdict(list)
    for bet in bets:
        groups[key(bet)].append(bet)
    rows = []
    for name, items in sorted(groups.items()):
        staked = sum(b.decision.stake for b in items)
        clvs = [c for c in (bet_clv(b, "pinnacle", method) for b in items) if c is not None]
        rows.append(
            {
                "key": name,
                "bets": len(items),
                "staked": staked,
                "profit": sum(b.profit for b in items),
                "roi": sum(b.profit for b in items) / staked if staked else None,
                "clv_pinnacle": float(np.mean(clvs)) if clvs else None,
            }
        )
    return rows


def _band(odd: float) -> str:
    for low, high in ODDS_BANDS:
        if low <= odd < high:
            return f"{low:.2f}–{min(high, 5.0):.2f}"
    return "fora da faixa"


def _curve(points: list[tuple[datetime, float]], initial: float) -> tuple[list[list[Any]], float]:
    peak, drawdown = initial, 0.0
    for _, value in points:
        peak = max(peak, value)
        drawdown = max(drawdown, (peak - value) / peak if peak > 0 else 0.0)
    step = max(1, math.ceil(len(points) / MAX_CURVE_POINTS))
    sampled = points[::step]
    if points and sampled[-1] is not points[-1]:
        sampled.append(points[-1])
    return [[moment.isoformat(), round(value, 4)] for moment, value in sampled], drawdown


def betting_report(
    result: EngineResult, method: DevigMethod, trials: int, initial: float, sharpe_variance: float | None
) -> dict[str, Any]:
    bets = result.bets
    if not bets:
        return {"bets": 0}
    stakes = np.array([b.decision.stake for b in bets])
    profits = np.array([b.profit for b in bets])
    returns = profits / stakes
    curve, drawdown = _curve(result.bankroll, initial)
    clv: dict[str, dict[str, Any]] = {}
    for reference in CLV_REFERENCES:
        values = np.array([c for c in (bet_clv(b, reference, method) for b in bets) if c is not None])
        if len(values) == 0:
            continue
        test = stats.mean_test(values)
        clv[reference] = {
            "n": len(values),
            "mean": float(values.mean()),
            "median": float(np.median(values)),
            "positive_share": float((values > 0).mean()),
            "t": test[0] if test else None,
            "p": test[1] if test else None,
        }
    roi_ci = stats.bootstrap_ratio_ci(profits, stakes)
    return {
        "bets": len(bets),
        "staked": float(stakes.sum()),
        "profit": float(profits.sum()),
        "roi": float(profits.sum() / stakes.sum()),
        "roi_ci": list(roi_ci) if roi_ci else None,
        "hit_rate": float((profits > 0).mean()),
        "average_odd": float(np.mean([b.decision.odd for b in bets])),
        "average_edge": _mean([b.decision.expected_profit for b in bets]),
        "final_bankroll": result.final_bankroll,
        "max_drawdown": drawdown,
        "ruined_at": result.ruined_at.isoformat() if result.ruined_at else None,
        "skipped_for_funds": result.skipped_for_funds,
        "sharpe": stats.sharpe(returns),
        "psr": stats.probabilistic_sharpe(returns),
        "dsr": stats.deflated_sharpe(returns, trials, sharpe_variance),
        "trials": trials,
        "clv": clv,
        "closing_edge": {ref: edge for ref in CLV_REFERENCES if (edge := closing_edge(bets, ref, method)) is not None},
        "closing_edge_by_selection": {
            selection: edge
            for selection in ("home", "draw", "away", "over", "under")
            if (edge := closing_edge([b for b in bets if b.decision.selection == selection], "pinnacle", method))
            is not None
        },
        "by_season": _group(bets, lambda b: b.match.info.season, method),
        "by_league": _group(bets, lambda b: b.match.info.league, method),
        "by_market": _group(bets, lambda b: b.decision.market, method),
        "by_odds_band": _group(bets, lambda b: _band(b.decision.odd), method),
        "by_stretch": _group(bets, lambda b: "reta final" if b.match.final_stretch else "resto da temporada", method),
        "bankroll": curve,
    }


def _mean(values: Iterable[float | None]) -> float | None:
    clean = [v for v in values if v is not None]
    return float(np.mean(clean)) if clean else None


def verdict(report: dict[str, Any], criteria: Criteria, is_control: bool) -> dict[str, Any]:
    """Aprovado só se passar em tudo o que foi pré-registrado. Controles nunca são aprovados: medem o motor."""
    bets = report.get("betting", {})
    checks: list[dict[str, Any]] = []
    n_bets = int(bets.get("bets", 0))
    checks.append(
        {"name": "Apostas suficientes", "ok": n_bets >= criteria.min_bets, "detail": f"{n_bets} de {criteria.min_bets}"}
    )

    if criteria.primary == "closing_edge":
        edge = (bets.get("closing_edge") or {}).get(criteria.clv_reference)
        edge_ok = bool(edge and edge["observed"] > edge["expected"] and edge["p"] < criteria.clv_max_p)
        detail = (
            "sem referência comparável"
            if not edge
            else f"venceu {edge['observed']:.1%} contra {edge['expected']:.1%} previstos, p = {edge['p']:.3f}"
        )
        checks.append(
            {
                "name": f"Vence mais do que o fechamento ({criteria.clv_reference}) previa",
                "ok": edge_ok,
                "detail": detail,
            }
        )
    else:
        clv = (bets.get("clv") or {}).get(criteria.clv_reference)
        clv_ok = bool(clv and clv["mean"] > 0 and clv["p"] is not None and clv["p"] < criteria.clv_max_p)
        detail = (
            "sem referência comparável"
            if not clv
            else f"média {clv['mean']:+.2%}, p = {clv['p']:.3f}"
            if clv["p"] is not None
            else f"média {clv['mean']:+.2%}"
        )
        checks.append({"name": f"CLV positivo contra {criteria.clv_reference}", "ok": clv_ok, "detail": detail})

    dsr = bets.get("dsr")
    checks.append(
        {
            "name": "Sharpe deflacionado pelo número de tentativas",
            "ok": dsr is not None and dsr >= criteria.min_dsr,
            "detail": "sem dados" if dsr is None else f"{dsr:.2f} (mínimo {criteria.min_dsr:.2f})",
        }
    )

    seasons = [s for s in bets.get("by_season", []) if s["bets"] >= 20]
    positive = sum(1 for s in seasons if (s["roi"] or 0) > 0)
    share = positive / len(seasons) if seasons else 0.0
    checks.append(
        {
            "name": "Consistência entre temporadas",
            "ok": bool(seasons) and share >= criteria.min_positive_seasons,
            "detail": f"ROI positivo em {positive} de {len(seasons)} temporadas",
        }
    )

    if is_control:
        status = "controle"
    elif n_bets < criteria.min_bets:
        status = "inconclusivo"
    elif all(c["ok"] for c in checks):
        status = "aprovado"
    else:
        status = "reprovado"
    return {"status": status, "checks": checks}


def build_report(
    result: EngineResult,
    method: DevigMethod,
    trials: int,
    initial: float,
    criteria: Criteria,
    is_control: bool,
    sharpe_variance: float | None = None,
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "matches": len(result.predictions),
        "forecast": forecast_quality(result.predictions, method),
        "betting": betting_report(result, method, trials, initial, sharpe_variance),
    }
    report["verdict"] = verdict(report, criteria, is_control)
    return report
