"""Meta-modelo (Fase 8): sem vantagem nos dados, ele reproduz o mercado; só aprende com jogos já revelados."""

import random
from datetime import UTC, datetime, timedelta

import pytest

from intellisports.evaluation.config import ModelSpec, build_model
from intellisports.evaluation.dataset import MatchInfo, MatchResult
from intellisports.forecasting.meta import MetaModel

START = datetime(2020, 8, 1, 14, tzinfo=UTC)


class NoModel:
    """Elo e Dixon-Coles desligados: o teste isola a regressão sobre o mercado."""

    def predict(self, match):
        return None

    def update(self, result):
        pass


def market_game(i: int, rng: random.Random) -> tuple[MatchInfo, MatchResult]:
    home = rng.uniform(0.25, 0.65)
    draw = rng.uniform(0.20, 0.30)
    away = max(0.05, 1 - home - draw)
    total = home + draw + away
    probs = {"home": home / total, "draw": draw / total, "away": away / total}
    margin = 1.05  # odds com 5% de margem
    prices = {k: 1 / (p * margin) for k, p in probs.items()}
    kickoff = START + timedelta(days=i)
    info = MatchInfo(
        i,
        "EPL",
        "2020/21",
        kickoff,
        kickoff - timedelta(days=1),
        1,
        2,
        "A",
        "B",
        1,
        38,
        pre_closing={("market_avg", "1x2", 0.0): prices},
    )
    outcome = rng.choices(["home", "draw", "away"], weights=[probs["home"], probs["draw"], probs["away"]])[0]
    hg, ag = {"home": (2, 0), "draw": (1, 1), "away": (0, 1)}[outcome]
    return info, MatchResult(info, hg, ag)


def test_meta_reproduces_market_when_there_is_no_edge():
    rng = random.Random(7)  # noqa: S311 (sorteio reproduzível de teste, não criptografia)
    model = MetaModel(C=1.0, refit_every=200, min_train=600)
    model.elo, model.dc = NoModel(), NoModel()
    games = [market_game(i, rng) for i in range(3000)]
    before_training = model.predict(games[0][0])
    assert before_training is None  # sem treino suficiente, não prevê (e não aposta)
    for info, result in games[:2500]:
        model.predict(info)
        model.update(result)
    errors = []
    for info, _ in games[2500:]:
        forecast = model.predict(info)
        prices = info.pre_closing[("market_avg", "1x2", 0.0)]
        implied = {k: 1 / v for k, v in prices.items()}
        fair = {k: v / sum(implied.values()) for k, v in implied.items()}
        errors.append(abs(forecast.probabilities[("1x2", 0.0)]["home"] - fair["home"]))
    assert sum(errors) / len(errors) < 0.03
    details = model.describe()
    assert details["fits"] >= 1 and details["train_1x2"] == 2500
    # O mercado domina: o coeficiente de "casa/empate" na classe casa é positivo; os de Elo e DC ficam em zero.
    home_coefs = details["coefficients_1x2"]["home"]
    assert home_coefs["mercado: casa/empate"] > 0.5
    assert home_coefs["Elo − mercado: casa/empate"] == pytest.approx(0.0, abs=1e-9)


def test_meta_never_trains_on_unrevealed_games():
    rng = random.Random(3)  # noqa: S311 (sorteio reproduzível de teste, não criptografia)
    model = MetaModel(min_train=50, refit_every=10)
    model.elo, model.dc = NoModel(), NoModel()
    for i in range(40):
        info, _ = market_game(i, rng)
        model.predict(info)  # decisões sem resultado revelado
    assert model.y_1x2 == [] and model.model_1x2 is None


def test_meta_is_registered_in_the_evaluator():
    assert isinstance(build_model(ModelSpec(name="meta_logit", params={"C": 0.5}), "proportional"), MetaModel)
    with pytest.raises(ValueError):
        from intellisports.evaluation.config import TrialConfig

        TrialConfig.model_validate(
            {
                "kind": "model",
                "model": {"name": "meta_logit", "params": {"lr": 1}},
                "leagues": ["EPL"],
                "evaluation_seasons": ["2020/21"],
            }
        )
