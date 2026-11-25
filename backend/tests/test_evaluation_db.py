"""Avaliador de ponta a ponta num banco de teste: leitura, descarte de dado corrompido, pré-registro, N e execução."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from intellisports.evaluation import dataset, trials
from intellisports.evaluation.config import TrialConfig
from intellisports.models import BacktestRun, Match, OddsQuote, Team, Trial, User

START = datetime(2018, 8, 11, 14, tzinfo=UTC)  # um sábado


@pytest.fixture
def db_with_seasons(session_factory):
    """Duas temporadas de 4 times: 2017/18 (aquecimento) e 2018/19 (avaliação)."""
    with session_factory() as db:
        user = User(email="a@exemplo.com", password_hash="x", adult_confirmed_at=datetime.now(UTC))
        teams = [Team(country="England", name=n) for n in ("A", "B", "C", "D")]
        db.add_all([user, *teams])
        db.flush()
        pairs = [(0, 1), (2, 3), (0, 2), (1, 3), (0, 3), (1, 2)]
        for season, offset in (("2017/18", -365), ("2018/19", 0)):
            for week, (h, a) in enumerate(pairs):
                kickoff = START + timedelta(days=offset + 7 * week)
                match = Match(
                    league="EPL",
                    season=season,
                    kickoff_utc=kickoff,
                    kickoff_has_time=True,
                    home_team_id=teams[h].id,
                    away_team_id=teams[a].id,
                    status="finished",
                    home_goals=week % 3,
                    away_goals=1,
                    source="football_data_co_uk",
                )
                db.add(match)
                db.flush()
                quotes = [
                    ("market_avg", "1x2", 0.0, "pre_closing", {"home": 1.9, "draw": 3.5, "away": 4.2}),
                    ("pinnacle", "1x2", 0.0, "closing", {"home": 1.95, "draw": 3.7, "away": 4.4}),
                    # Mercado corrompido (soma 74%): não pode chegar ao backtest.
                    ("market_avg", "ah", -0.5, "pre_closing", {"home": 1.97, "away": 4.32}),
                ]
                for bookmaker, market, line, phase, prices in quotes:
                    for selection, price in prices.items():
                        db.add(
                            OddsQuote(
                                match_id=match.id,
                                kickoff_utc=kickoff,
                                source="football_data_co_uk",
                                bookmaker=bookmaker,
                                market=market,
                                line=line,
                                selection=selection,
                                phase=phase,
                                price=price,
                            )
                        )
        db.commit()
        user_id = user.id
    return session_factory, user_id


def test_load_separates_before_and_after_and_drops_corrupt_markets(db_with_seasons):
    factory, _ = db_with_seasons
    with factory() as db:
        matches = dataset.load(db, ["EPL"], ["2017/18", "2018/19"], ["market_avg", "pinnacle"])
    assert len(matches) == 12
    first = matches[0]
    assert ("market_avg", "1x2", 0.0) in first.info.pre_closing
    assert ("market_avg", "ah", -0.5) not in first.info.pre_closing  # descartado por implausível
    assert ("pinnacle", "1x2", 0.0) in first.closing and ("pinnacle", "1x2", 0.0) not in first.info.pre_closing
    assert first.info.decision_utc < first.info.kickoff_utc  # sábado: decisão na sexta
    assert first.info.rounds_total == 6 and first.info.round == 1


def _control(**betting):
    return TrialConfig.model_validate(
        {
            "kind": "control",
            "model": {"name": "market"},
            "leagues": ["EPL"],
            "warmup_seasons": ["2017/18"],
            "evaluation_seasons": ["2018/19"],
            "betting": {"rule": "favorite", **betting},
        }
    )


def test_register_run_and_count(db_with_seasons):
    factory, user_id = db_with_seasons
    with factory() as db:
        trial, created = trials.register(db, user_id, "Favorito", "Controle do motor.", _control(), "ROI negativo.")
        again, created_again = trials.register(db, user_id, "Outro nome", "Outra hipótese", _control())
        assert created and not created_again and again.id == trial.id  # mesma configuração = mesmo teste
        assert trials.trial_count(db, user_id) == 0  # controles não contam no N

        run = trials.execute(db, trial, trials.start_run(db, trial))
        assert run.status == "done", run.error_code
        report = run.report
        assert report["matches"] == 6 and report["betting"]["bets"] == 6
        assert report["verdict"]["status"] == "controle"
        assert report["betting"]["clv"]["pinnacle"]["n"] == 6
        # Comparação com o mercado só a partir de 10 jogos pareados: com 6, ela não aparece (em vez de enganar).
        assert report["forecast"]["1x2"]["n"] == 6 and report["forecast"]["1x2"]["benchmarks"] == {}
        assert trials.official_run(db, trial.id).id == run.id


def test_strategies_count_in_n_even_before_running(db_with_seasons):
    factory, user_id = db_with_seasons
    with factory() as db:
        for i in range(3):
            db.add(
                Trial(
                    user_id=user_id,
                    kind="strategy",
                    name=f"Estratégia {i}",
                    hypothesis="h",
                    config={},
                    config_hash=uuid.uuid4().hex * 2,
                    counts_in_n=True,
                )
            )
        db.commit()
        assert trials.trial_count(db, user_id) == 3


def test_a_running_trial_cannot_start_twice_but_a_stale_one_is_closed(db_with_seasons):
    factory, user_id = db_with_seasons
    with factory() as db:
        trial, _ = trials.register(db, user_id, "Favorito", "Controle.", _control())
        run = trials.start_run(db, trial)
        with pytest.raises(trials.TrialError):
            trials.start_run(db, trial)
        run.started_at = datetime.now(UTC) - timedelta(hours=3)
        db.commit()
        trials.start_run(db, trial)
        db.refresh(run)
        assert (run.status, run.error_code) == ("error", "interrupted")


def test_error_is_recorded_as_a_code(db_with_seasons):
    factory, user_id = db_with_seasons
    with factory() as db:
        config = _control()
        config.leagues = ["SERIE_A"]  # sem jogos no banco de teste
        trial, _ = trials.register(db, user_id, "Sem dados", "Controle.", config)
        run = trials.execute(db, trial, trials.start_run(db, trial))
        assert (run.status, run.error_code) == ("error", "no_data")
        assert db.query(BacktestRun).count() == 1


def test_old_config_without_new_default_fields_is_the_same_trial(db_with_seasons):
    """Um campo novo com valor padrão não pode transformar um teste antigo em "novo" (inflaria o N)."""
    factory, user_id = db_with_seasons
    with factory() as db:
        trial, _ = trials.register(db, user_id, "Favorito", "Controle.", _control())
        old = dict(trial.config)
        old["betting"] = {k: v for k, v in old["betting"].items() if k != "price_phase"}  # como era antes do campo
        trial.config, trial.config_hash = old, "hash-antigo"
        db.commit()
        again, created = trials.register(db, user_id, "Favorito", "Controle.", _control())
        assert not created and again.id == trial.id
