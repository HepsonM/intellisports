"""Motor de avaliação: vazamento, momento da decisão, apostas, CLV, estatística, pré-registro e N."""

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest
from pydantic import ValidationError

from intellisports.evaluation import engine, metrics, stats
from intellisports.evaluation.config import TrialConfig
from intellisports.evaluation.controls import MarketModel, NoisyMarketModel
from intellisports.evaluation.dataset import EvalMatch, MatchInfo, MatchResult, decision_time
from intellisports.evaluation.forecast import Forecast
from intellisports.evaluation.staking import BettingConfig, decide
from intellisports.risk_limits import UserRiskLimits

FRIDAY = datetime(2026, 2, 6, tzinfo=UTC)  # uma sexta-feira


def _match(
    match_id: int,
    kickoff: datetime,
    score: tuple[int, int] = (1, 0),
    season: str = "2025/26",
    pre: dict | None = None,
    closing: dict | None = None,
) -> EvalMatch:
    pre = pre if pre is not None else {("market_avg", "1x2", 0.0): {"home": 2.0, "draw": 3.4, "away": 3.9}}
    info = MatchInfo(
        id=match_id,
        league="EPL",
        season=season,
        kickoff_utc=kickoff,
        decision_utc=decision_time(kickoff, bool(pre)),
        home_team_id=match_id * 2,
        away_team_id=match_id * 2 + 1,
        home=f"Casa {match_id}",
        away=f"Fora {match_id}",
        round=10,
        rounds_total=38,
        pre_closing=pre,
    )
    return EvalMatch(info, MatchResult(info, *score), closing or {})


# --- momento da decisão e vazamento --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kickoff", "expected"),
    [
        (datetime(2026, 2, 7, 15, tzinfo=UTC), datetime(2026, 2, 6, 12, tzinfo=UTC)),  # sábado -> sexta
        (datetime(2026, 2, 8, 16, 30, tzinfo=UTC), datetime(2026, 2, 6, 12, tzinfo=UTC)),  # domingo -> sexta
        (datetime(2026, 2, 9, 20, tzinfo=UTC), datetime(2026, 2, 6, 12, tzinfo=UTC)),  # segunda -> sexta
        (datetime(2026, 2, 6, 19, 30, tzinfo=UTC), datetime(2026, 2, 6, 12, tzinfo=UTC)),  # sexta à noite -> sexta
        (datetime(2026, 2, 10, 19, 45, tzinfo=UTC), datetime(2026, 2, 10, 12, tzinfo=UTC)),  # terça -> terça
        (datetime(2026, 2, 12, 20, tzinfo=UTC), datetime(2026, 2, 10, 12, tzinfo=UTC)),  # quinta -> terça
    ],
)
def test_decision_time_is_the_pre_closing_collection(kickoff, expected):
    assert decision_time(kickoff, has_pre_closing=True) == expected


def test_without_pre_closing_the_decision_is_at_kickoff():
    kickoff = datetime(2026, 2, 8, 16, tzinfo=UTC)
    assert decision_time(kickoff, has_pre_closing=False) == kickoff


class SpyModel:
    """Registra o que já sabia em cada previsão, para provar que nunca viu o futuro."""

    def __init__(self) -> None:
        self.seen: list[MatchResult] = []
        self.violations: list[str] = []

    def predict(self, match: MatchInfo) -> Forecast | None:
        for result in self.seen:
            if result.info.kickoff_utc + engine.REVEAL_AFTER_KICKOFF > match.decision_utc:
                self.violations.append(f"{result.info.id} antes de {match.id}")
        return MarketModel().predict(match)

    def update(self, result: MatchResult) -> None:
        self.seen.append(result)


def test_engine_never_reveals_a_result_before_the_decision():
    # Sábado e domingo do mesmo fim de semana: a decisão dos dois é na sexta, então o resultado de sábado
    # não pode chegar à previsão de domingo.
    matches = []
    for week in range(6):
        base = FRIDAY + timedelta(days=7 * week)
        matches += [
            _match(week * 10 + 1, base + timedelta(days=1, hours=15)),
            _match(week * 10 + 2, base + timedelta(days=2, hours=16)),
            _match(week * 10 + 3, base + timedelta(days=5, hours=20)),  # quarta: decisão na terça
        ]
    spy = SpyModel()
    engine.run(matches, spy, BettingConfig(), ["2025/26"])
    assert spy.violations == []
    assert len(spy.seen) == len(matches)


def test_saturday_result_is_known_by_the_next_tuesday_decision():
    saturday = _match(1, FRIDAY + timedelta(days=1, hours=15))
    wednesday = _match(2, FRIDAY + timedelta(days=5, hours=20))
    sunday = _match(3, FRIDAY + timedelta(days=2, hours=16))
    known_at: dict[int, set[int]] = {}

    class Recorder(SpyModel):
        def predict(self, match: MatchInfo) -> Forecast | None:
            known_at[match.id] = {r.info.id for r in self.seen}
            return None

    engine.run([saturday, sunday, wednesday], Recorder(), BettingConfig(), ["2025/26"])
    assert known_at == {1: set(), 3: set(), 2: {1, 3}}


def test_warmup_seasons_teach_the_model_but_are_not_evaluated():
    warm = _match(1, FRIDAY + timedelta(days=1), season="2024/25")
    evaluated = _match(2, FRIDAY + timedelta(days=8), season="2025/26")
    spy = SpyModel()
    result = engine.run([warm, evaluated], spy, BettingConfig(rule="favorite"), ["2025/26"])
    assert [m.info.id for m, _ in result.predictions] == [2]
    assert [b.match.info.id for b in result.bets] == [2]
    assert {r.info.id for r in spy.seen} == {1, 2}


# --- apostas ---------------------------------------------------------------------------------------------------------


class Fixed:
    def __init__(self, probs: dict[str, float]) -> None:
        self.probs = probs

    def predict(self, match: MatchInfo) -> Forecast:
        return Forecast(probabilities={("1x2", 0.0): self.probs})

    def update(self, result: MatchResult) -> None:
        pass


def test_value_bet_respects_edge_odds_range_and_one_bet_per_market():
    info = _match(
        1, FRIDAY + timedelta(days=1), pre={("market_avg", "1x2", 0.0): {"home": 1.30, "draw": 6.0, "away": 2.6}}
    ).info
    forecast = Forecast(probabilities={("1x2", 0.0): {"home": 0.80, "draw": 0.02, "away": 0.18}})
    # Casa: EV = 0,8 × 1,30 − 1 = +4%, mas a odd 1,30 está abaixo de 1,40. Fora: 0,18 × 2,6 − 1 = −53%.
    assert decide(BettingConfig(min_edge=0.03), info, forecast, 1000, 1000) == []
    forecast = Forecast(probabilities={("1x2", 0.0): {"home": 0.56, "draw": 0.02, "away": 0.42}})
    (bet,) = decide(BettingConfig(min_edge=0.03), info, forecast, 1000, 1000)
    assert (bet.selection, bet.odd, bet.stake) == ("away", 2.6, 10.0)  # 1% da banca inicial
    assert bet.expected_profit == pytest.approx(0.42 * 2.6 - 1)


def test_kelly_stake_is_capped_by_the_risk_limits():
    info = _match(
        1, FRIDAY + timedelta(days=1), pre={("market_avg", "1x2", 0.0): {"home": 2.0, "draw": 3.4, "away": 3.9}}
    ).info
    huge_edge = Forecast(probabilities={("1x2", 0.0): {"home": 0.9, "draw": 0.05, "away": 0.05}})
    (bet,) = decide(BettingConfig(staking="kelly"), info, huge_edge, 500, 1000)
    assert bet.stake == pytest.approx(5.0)  # Kelly cheio seria 80%; 1/4 = 20%; o teto de 1% da banca atual vence
    small_edge = Forecast(probabilities={("1x2", 0.0): {"home": 0.51, "draw": 0.25, "away": 0.24}})
    (bet,) = decide(BettingConfig(staking="kelly", min_edge=0.01), info, small_edge, 1000, 1000)
    assert bet.stake == pytest.approx(0.25 * 0.02 / 1.0 * 1000)  # 1/4 de Kelly com EV de 2% à odd 2,00


def test_tighter_user_limits_are_respected():
    info = _match(1, FRIDAY + timedelta(days=1)).info
    config = BettingConfig(rule="favorite", limits=UserRiskLimits(stake_fraction=0.005, max_odds=1.9))
    assert decide(config, info, None, 1000, 1000) == []  # o favorito paga 2,00, acima do máximo de 1,90


def test_control_rules():
    info = _match(1, FRIDAY + timedelta(days=1)).info
    assert decide(BettingConfig(rule="favorite"), info, None, 1000, 1000)[0].selection == "home"
    assert decide(BettingConfig(rule="longshot"), info, None, 1000, 1000)[0].selection == "away"


def test_engine_settles_and_tracks_the_bankroll():
    matches = [
        _match(1, FRIDAY + timedelta(days=1), score=(2, 0)),
        _match(2, FRIDAY + timedelta(days=8), score=(0, 1)),
    ]
    result = engine.run(matches, Fixed({"home": 0.6, "draw": 0.2, "away": 0.2}), BettingConfig(), ["2025/26"])
    assert [round(b.profit, 2) for b in result.bets] == [10.0, -10.0]  # odd 2,00: ganha 10, depois perde 10
    assert result.final_bankroll == pytest.approx(1000.0)


# --- CLV e métricas ---------------------------------------------------------------------------------------------------


def test_clv_against_each_reference():
    closing = {
        ("pinnacle", "1x2", 0.0): {"home": 1.90, "draw": 3.6, "away": 4.4},
        ("market_avg", "1x2", 0.0): {"home": 1.85, "draw": 3.5, "away": 4.2},
    }
    match = _match(1, FRIDAY + timedelta(days=1), closing=closing)
    result = engine.run([match], Fixed({"home": 0.6, "draw": 0.2, "away": 0.2}), BettingConfig(), ["2025/26"])
    (bet,) = result.bets
    fair_home = (1 / 1.90) / (1 / 1.90 + 1 / 3.6 + 1 / 4.4)
    assert metrics.bet_clv(bet, "pinnacle", "proportional") == pytest.approx(2.0 * fair_home - 1)
    assert metrics.bet_clv(bet, "betfair_exchange", "proportional") is None  # sem fechamento da Betfair


def test_clv_is_not_comparable_when_the_asian_line_moved():
    pre = {("market_avg", "ah", -0.5): {"home": 2.0, "away": 1.9}}
    closing = {("pinnacle", "ah", -0.75): {"home": 2.1, "away": 1.8}}
    match = _match(1, FRIDAY + timedelta(days=1), pre=pre, closing=closing)
    model = MarketModel()
    bets = engine.run([match], model, BettingConfig(markets=("ah",), rule="favorite"), ["2025/26"]).bets
    assert metrics.bet_clv(bets[0], "pinnacle", "proportional") is None


def test_market_model_forecast_matches_its_benchmark():
    matches = [_match(i, FRIDAY + timedelta(days=7 * i), score=(i % 3, 1)) for i in range(1, 20)]
    result = engine.run(matches, MarketModel(), BettingConfig(), ["2025/26"])
    quality = metrics.forecast_quality(result.predictions, "proportional")
    bench = quality["1x2"]["benchmarks"]["pre_closing_market_avg"]
    assert bench["log_loss_diff"][0] == pytest.approx(0.0, abs=1e-12)
    assert result.bets == []  # o mercado nunca vê valor contra ele mesmo: o EV é sempre a margem negativa


def test_noisy_market_is_reproducible():
    info = _match(1, FRIDAY + timedelta(days=1)).info
    first = NoisyMarketModel(noise=0.3, seed=3).predict(info)
    second = NoisyMarketModel(noise=0.3, seed=3).predict(info)
    assert first is not None and first.probabilities == second.probabilities
    assert first.probabilities != MarketModel().predict(info).probabilities


def test_deflation_grows_with_the_number_of_trials():
    rng = np.random.default_rng(1)
    returns = rng.normal(0.03, 1.0, 2000)
    one, many = stats.deflated_sharpe(returns, 1), stats.deflated_sharpe(returns, 200)
    assert one is not None and many is not None and many < one
    assert stats.expected_max_sharpe(1, 0.01) == 0.0
    assert stats.expected_max_sharpe(100, 0.01) > stats.expected_max_sharpe(10, 0.01) > 0


def test_mean_test_and_bootstrap():
    rng = np.random.default_rng(2)
    t, p = stats.mean_test(rng.normal(0.02, 0.05, 500))
    assert t > 0 and p < 0.01
    profits = rng.normal(0.0, 1.0, 400)
    low, high = stats.bootstrap_ratio_ci(profits, np.ones(400))
    assert low < profits.mean() < high


def test_verdict_controls_are_never_approved():
    report = {
        "betting": {
            "bets": 5000,
            "clv": {"pinnacle": {"mean": 0.05, "p": 0.0001}},
            "dsr": 0.99,
            "by_season": [{"bets": 100, "roi": 0.1}] * 5,
        }
    }
    assert metrics.verdict(report, metrics.Criteria(), is_control=True)["status"] == "controle"
    assert metrics.verdict(report, metrics.Criteria(), is_control=False)["status"] == "aprovado"
    report["betting"]["bets"] = 100
    assert metrics.verdict(report, metrics.Criteria(), is_control=False)["status"] == "inconclusivo"


# --- pré-registro ----------------------------------------------------------------------------------------------------


def _config(**changes):
    base = {
        "kind": "control",
        "model": {"name": "market"},
        "leagues": ["EPL"],
        "warmup_seasons": ["2017/18"],
        "evaluation_seasons": ["2018/19", "2019/20"],
    }
    return TrialConfig.model_validate({**base, **changes})


def test_hash_identifies_the_configuration():
    assert _config().config_hash() == _config().config_hash()
    assert _config().config_hash() != _config(evaluation_seasons=["2018/19"]).config_hash()


@pytest.mark.parametrize(
    "changes",
    [
        {"criteria": {"min_bets": 100}},  # afrouxar critério
        {"criteria": {"clv_max_p": 0.10}},
        {"criteria": {"min_dsr": 0.80}},
        {"betting": {"stake_fraction": 0.02}},  # afrouxar risco
        {"betting": {"kelly_fraction": 0.5}},
        {"betting": {"max_odds": 8.0}},
        {"kind": "strategy"},  # modelo de mercado só como controle
        {"warmup_seasons": ["2019/20"]},  # aquecimento depois da avaliação
        {"leagues": ["MLS"]},
        {"evaluation_seasons": ["1999/00"]},
    ],
)
def test_invalid_or_looser_configs_are_rejected(changes):
    with pytest.raises(ValidationError):
        _config(**changes)


def test_tighter_criteria_are_accepted():
    config = _config(criteria={"min_bets": 1000, "clv_max_p": 0.01, "min_dsr": 0.99})
    assert config.criteria_config().min_bets == 1000


def test_bankroll_ruin_stops_betting():
    """Aposta fixa de 10 (1% de 1.000) perdendo sempre: depois de 100 derrotas a banca quebra e as apostas param."""
    matches = [_match(i, FRIDAY + timedelta(days=7 * i, hours=24), score=(0, 1)) for i in range(1, 131)]
    result = engine.run(matches, Fixed({"home": 0.6, "draw": 0.2, "away": 0.2}), BettingConfig(), ["2025/26"])
    assert len(result.bets) == 100
    assert result.final_bankroll == pytest.approx(0.0)
    assert result.ruined_at == matches[99].info.kickoff_utc + engine.REVEAL_AFTER_KICKOFF
    assert len(result.predictions) == 130  # as previsões continuam sendo avaliadas


def test_cannot_stake_money_already_at_risk():
    """Banca de 1.000, aposta fixa de 10 e 101 jogos no mesmo sábado: só 100 apostas cabem no saldo livre."""
    matches = [_match(i, FRIDAY + timedelta(days=1, hours=15)) for i in range(1, 102)]
    result = engine.run(matches, Fixed({"home": 0.6, "draw": 0.2, "away": 0.2}), BettingConfig(), ["2025/26"])
    assert len(result.bets) == 100 and result.skipped_for_funds == 1


# --- preço no fechamento e o critério "vencer o fechamento" -------------------------------------------------------


def test_closing_price_bets_at_kickoff_with_closing_odds():
    closing = {
        ("market_avg", "1x2", 0.0): {"home": 2.1, "draw": 3.3, "away": 3.6},
        ("pinnacle", "1x2", 0.0): {"home": 2.2, "draw": 3.4, "away": 3.7},
    }
    match = _match(1, FRIDAY + timedelta(days=1, hours=15), pre={}, closing=closing)
    config = BettingConfig(rule="favorite", price_phase="closing")
    result = engine.run([match], Fixed({"home": 0.6, "draw": 0.2, "away": 0.2}), config, ["2025/26"])
    (bet,) = result.bets
    assert bet.decision.odd == 2.1  # odd de fechamento da média, não a de sexta
    assert decide(config, match.info, None, 1000, 1000) == []  # sem o livro de fechamento, nada a apostar


def test_closing_edge_counts_wins_against_fair_closing():
    closing = {("pinnacle", "1x2", 0.0): {"home": 2.0, "draw": 3.6, "away": 3.9}}
    matches = [
        _match(i, FRIDAY + timedelta(days=7 * i), score=(1, 0) if i % 2 else (0, 0), pre={}, closing=closing)
        for i in range(1, 41)
    ]
    closing_avg = {**closing, ("market_avg", "1x2", 0.0): {"home": 1.95, "draw": 3.4, "away": 3.7}}
    matches = [EvalMatch(m.info, m.result, closing_avg) for m in matches]
    config = BettingConfig(rule="home", price_phase="closing")
    result = engine.run(matches, Fixed({"home": 0.6, "draw": 0.2, "away": 0.2}), config, ["2025/26"])
    edge = metrics.closing_edge(result.bets, "pinnacle", "proportional")
    fair_home = (1 / 2.0) / (1 / 2.0 + 1 / 3.6 + 1 / 3.9)
    assert edge["n"] == 40 and edge["observed"] == pytest.approx(0.5) and edge["expected"] == pytest.approx(fair_home)
    assert 0 < edge["p"] < 1


def test_closing_price_requires_the_closing_edge_criterion_and_vice_versa():
    with pytest.raises(ValidationError):
        _config(betting={"price_phase": "closing"})
    with pytest.raises(ValidationError):
        _config(criteria={"primary": "closing_edge"})
    ok = _config(betting={"price_phase": "closing"}, criteria={"primary": "closing_edge"})
    assert ok.betting_config().price_phase == "closing"
