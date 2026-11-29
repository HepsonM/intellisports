"""Máquina do tempo: condições só com o passado, N por configuração, exploração nunca aprovada, validação única."""

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from intellisports.evaluation import trials
from intellisports.evaluation.dataset import MatchInfo, MatchResult, decision_time
from intellisports.forecasting.conditions import ConditionsModel
from intellisports.models import BacktestRun, Match, OddsQuote, Team, TimeMachineRun, User
from intellisports.services import time_machine as tm

START = datetime(2018, 8, 11, 14, tzinfo=UTC)  # um sábado


def _info(i: int, home: int, away: int, pre: dict | None = None) -> MatchInfo:
    kickoff = START + timedelta(days=7 * i)
    pre = pre if pre is not None else {("market_avg", "1x2", 0.0): {"home": 2.0, "draw": 3.4, "away": 3.9}}
    return MatchInfo(
        id=i, league="EPL", season="2018/19", kickoff_utc=kickoff, decision_utc=decision_time(kickoff, True),
        home_team_id=home, away_team_id=away, home=str(home), away=str(away), round=i, rounds_total=38,
        pre_closing=pre,
    )  # fmt: skip


def test_form_uses_only_games_already_played():
    model = ConditionsModel(market="1x2", selection="home", home_form_min=15)
    for i in range(5):  # time 1 vence 5 seguidas
        info = _info(i, 1, 100 + i)
        assert model.predict(info) is None  # antes do quinto jogo não há forma de 5 jogos
        model.update(MatchResult(info, 2, 0))
    forecast = model.predict(_info(5, 1, 200))
    assert forecast is not None and forecast.picks == {"1x2": "home"}
    model.update(MatchResult(_info(5, 1, 200), 0, 1))  # a derrota só conta depois do jogo
    assert model.predict(_info(6, 1, 300)) is None


def test_value_against_pinnacle_condition():
    pre = {
        ("pinnacle", "1x2", 0.0): {"home": 2.0, "draw": 3.6, "away": 4.0},
        ("market_avg", "1x2", 0.0): {"home": 2.2, "draw": 3.4, "away": 3.7},
    }
    model = ConditionsModel(market="1x2", selection="home", price_source="market_avg", ev_min=0.05)
    assert model.predict(_info(0, 1, 2, pre)) is not None  # 2,2 × ~0,487 − 1 ≈ +7%
    strict = ConditionsModel(market="1x2", selection="home", price_source="market_avg", ev_min=0.10)
    assert strict.predict(_info(0, 1, 2, pre)) is None
    no_pinnacle = {("market_avg", "1x2", 0.0): pre[("market_avg", "1x2", 0.0)]}
    assert model.predict(_info(0, 1, 2, no_pinnacle)) is None  # sem a referência, não aposta


def test_unknown_condition_and_bad_selection_are_refused():
    with pytest.raises(ValueError):
        ConditionsModel(market="1x2", selection="home", invented=1)
    with pytest.raises(ValidationError):
        tm.Conditions(market="ou", selection="home")
    with pytest.raises(ValidationError):
        tm.Conditions(market="1x2", selection="home", odd_min=1.2)  # abaixo da faixa do Agente de Risco
    with pytest.raises(ValidationError):
        tm.Conditions(market="1x2", selection="home", home_form_min=10, home_form_max=5)


def test_same_conditions_same_config_and_league_order_does_not_matter():
    a = tm.Conditions(market="1x2", selection="away", leagues=["EPL", "SERIE_A"], away_form_min=10)
    b = tm.Conditions(market="1x2", selection="away", leagues=["SERIE_A", "EPL"], away_form_min=10)
    assert tm.trial_config(a, tm.EXPLORE_SEASONS).config_hash() == tm.trial_config(b, tm.EXPLORE_SEASONS).config_hash()
    explore, validate = tm.trial_config(a, tm.EXPLORE_SEASONS), tm.trial_config(a, tm.RESERVE_SEASONS)
    assert explore.config_hash() != validate.config_hash()
    assert set(validate.evaluation_seasons).isdisjoint(tm.EXPLORE_SEASONS)
    assert validate.warmup_seasons == [tm.EXPLORE_SEASONS[-1]]  # aquece sem apostar


@pytest.fixture
def seeded(session_factory):
    with session_factory() as db:
        user = User(email="tm@exemplo.com", password_hash="x", adult_confirmed_at=datetime.now(UTC))
        teams = [Team(country="England", name=n) for n in ("A", "B", "C", "D")]
        db.add_all([user, *teams])
        db.flush()
        pairs = [(0, 1), (2, 3), (0, 2), (1, 3), (0, 3), (1, 2)]
        for week, (h, a) in enumerate(pairs):
            match = Match(
                league="EPL", season="2018/19", kickoff_utc=START + timedelta(days=7 * week), kickoff_has_time=True,
                home_team_id=teams[h].id, away_team_id=teams[a].id, status="finished", home_goals=week % 3,
                away_goals=1, source="football_data_co_uk",
            )  # fmt: skip
            db.add(match)
            db.flush()
            quotes = [
                ("market_avg", "pre_closing", {"home": 1.9, "draw": 3.5, "away": 4.2}),
                ("pinnacle", "closing", {"home": 1.95, "draw": 3.7, "away": 4.4}),
            ]
            for bookmaker, phase, prices in quotes:
                for selection, price in prices.items():
                    db.add(
                        OddsQuote(
                            match_id=match.id,
                            kickoff_utc=match.kickoff_utc,
                            bookmaker=bookmaker,
                            market="1x2",
                            line=0.0,
                            selection=selection,
                            phase=phase,
                            price=price,
                            source="football_data_co_uk",
                        )  # fmt: skip
                    )
        db.commit()
        db.expunge_all()  # recarrega do banco, como numa requisição nova
        user = db.get(User, user.id)
        yield db, user


def test_explore_counts_once_never_approves_and_validates_once(seeded):
    db, user = seeded
    before = trials.trial_count(db, user.id)
    conditions = tm.Conditions(market="1x2", selection="home", leagues=["EPL"])
    row, run = tm.explore(db, user.id, conditions)
    assert run is not None and trials.trial_count(db, user.id) == before + 1
    tm.execute(db, row, run)
    done = db.get(BacktestRun, run.id)
    assert done.status == "done" and done.report["betting"]["bets"] == 6
    assert done.report["verdict"]["status"] == "exploracao"  # nunca "aprovado": não gera sinais

    again, rerun = tm.explore(db, user.id, conditions)
    assert again.id == row.id and rerun is None and trials.trial_count(db, user.id) == before + 1

    validation, vrun = tm.validate(db, user.id, row.id)
    assert validation.role == "validate" and validation.parent_id == row.id
    assert trials.trial_count(db, user.id) == before + 2
    with pytest.raises(tm.TimeMachineError) as error:
        tm.validate(db, user.id, row.id)
    assert error.value.code == "already_validated"
    assert db.query(TimeMachineRun).count() == 2

    view = tm.overview(db, user.id)
    assert view["recent"][0]["role"] in ("explore", "validate")
    assert any(item["validated"] for item in view["recent"] if item["role"] == "explore")


def test_validate_waits_for_the_exploration(seeded):
    db, user = seeded
    row, _ = tm.explore(db, user.id, tm.Conditions(market="1x2", selection="away", leagues=["EPL"]))
    with pytest.raises(tm.TimeMachineError) as error:
        tm.validate(db, user.id, row.id)
    assert error.value.code == "not_ready"


def test_live_explore_counts_once_and_validates_only_new_games(session_factory):
    from intellisports.services import alerts
    from intellisports.services import time_machine_live as live

    with session_factory() as db:
        user = User(email="vivo@exemplo.com", password_hash="x", adult_confirmed_at=datetime.now(UTC))
        db.add(user)
        db.commit()
        now = datetime(2026, 11, 29, 12, tzinfo=UTC)
        before = trials.trial_count(db, user.id)
        config = alerts.RuleConfig(minute_from=60, minute_to=80, score_state="level", pressure_side="either")
        row, new = live.explore(db, user.id, config, now)
        assert new and trials.trial_count(db, user.id) == before + 1
        again, new_again = live.explore(db, user.id, config, now)
        assert again.id == row.id and not new_again and trials.trial_count(db, user.id) == before + 1
        assert row.result["games"] == 0 and row.trial_id is None

        validation = live.validate(db, user.id, row.id, now)
        assert trials.trial_count(db, user.id) == before + 1  # a mesma hipótese em jogos novos não soma de novo
        with pytest.raises(live.LiveError):
            live.validate(db, user.id, row.id, now)
        item = live.summary(db, validation, now)
        assert item["verdict"]["status"] == "em andamento" and item["role"] == "validate"
        view = live.overview(db, user.id, now)
        assert view["validations"][0]["parent_id"] == str(row.id)
        assert tm.overview(db, user.id)["recent"] == []  # o pré-jogo não mistura o ao vivo
