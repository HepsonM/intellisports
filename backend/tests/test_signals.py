"""Modo Aprovação: só componentes aprovados geram sinais; aprovar re-precifica e passa pelo Agente de Risco."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.evaluation.config import TrialConfig
from intellisports.evaluation.forecast import Forecast
from intellisports.models import (
    BacktestRun,
    Match,
    OddsSnapshot,
    OddsSnapshotRun,
    PaperBet,
    Signal,
    Team,
    Trial,
    User,
)
from intellisports.services import paper_betting, signals

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
CONFIG = TrialConfig.model_validate(
    {
        "kind": "model",
        "model": {"name": "elo"},
        "leagues": ["EPL"],
        "warmup_seasons": ["2024/25"],
        "evaluation_seasons": ["2025/26"],
    }
)


class FakeModel:
    """Vê o mandante com 60%: valor contra a odd 2,00 (lucro esperado de 20%)."""

    def __init__(self) -> None:
        self.updates: list[datetime] = []

    def update(self, result) -> None:
        self.updates.append(result.info.kickoff_utc)

    def predict(self, match) -> Forecast:
        return Forecast(probabilities={("1x2", 0.0): {"home": 0.6, "draw": 0.25, "away": 0.15}})


@pytest.fixture
def world(session_factory):
    with session_factory() as db:
        user = User(email="c@exemplo.com", password_hash="x", adult_confirmed_at=NOW)
        teams = [Team(country="England", name=n) for n in ("A", "B", "C", "D")]
        db.add_all([user, *teams])
        db.flush()
        past = Match(
            league="EPL",
            season="2026/27",
            kickoff_utc=NOW - timedelta(days=3),
            home_team_id=teams[0].id,
            away_team_id=teams[1].id,
            status="finished",
            home_goals=1,
            away_goals=0,
            source="x",
        )
        future = Match(
            league="EPL",
            season="2026/27",
            kickoff_utc=NOW + timedelta(hours=5),
            home_team_id=teams[2].id,
            away_team_id=teams[3].id,
            status="scheduled",
            source="football_data_org",
        )
        db.add_all([past, future])
        db.flush()
        run = OddsSnapshotRun(captured_at=NOW - timedelta(minutes=5), league="EPL", events=1, linked=1, unmatched=[])
        db.add(run)
        db.flush()
        for selection, price in {"home": 2.0, "draw": 3.4, "away": 3.9}.items():
            db.add(
                OddsSnapshot(
                    run_id=run.id,
                    captured_at=run.captured_at,
                    match_id=future.id,
                    bookmaker="market_avg",
                    market="1x2",
                    line=0.0,
                    selection=selection,
                    price=price,
                    books=6,
                )
            )
        db.commit()
        ids = (user.id, future.id)
    return session_factory, ids


def register(db, user_id, verdict: str, kind: str = "model") -> Trial:
    config = CONFIG.model_copy(update={"kind": kind})
    trial = Trial(
        user_id=user_id,
        kind=kind,
        name="Modelo X",
        hypothesis="h",
        config=config.model_dump(mode="json"),
        config_hash=f"hash-{verdict}-{kind}",
        counts_in_n=kind != "control",
    )
    db.add(trial)
    db.flush()
    db.add(BacktestRun(trial_id=trial.id, status="done", report={"verdict": {"status": verdict}}))
    db.commit()
    return trial


def test_without_approved_components_there_are_no_signals(world):
    factory, (user_id, _) = world
    with factory() as db:
        register(db, user_id, "reprovado")
        summary = signals.generate(db, db.get(User, user_id), NOW, build=lambda *_: FakeModel())
        assert summary.components == 0 and summary.created == 0
        assert "regra 6" in summary.notes[0]
        assert db.query(Signal).count() == 0


def test_approved_component_generates_explained_signal_without_future_data(world):
    factory, (user_id, match_id) = world
    model = FakeModel()
    with factory() as db:
        register(db, user_id, "aprovado")
        summary = signals.generate(db, db.get(User, user_id), NOW, build=lambda *_: model)
        assert (summary.components, summary.matches, summary.created) == (1, 1, 1)
        assert model.updates and all(t < NOW for t in model.updates)  # só jogos já disputados
        signal = db.query(Signal).one()
        assert (signal.match_id, signal.selection, signal.odd) == (match_id, "home", 2.0)
        assert signal.expected_profit == pytest.approx(0.2)
        assert "60,0% de chance" in signal.explanation and "C × D" in signal.explanation
        # Gerar de novo não duplica.
        assert signals.generate(db, db.get(User, user_id), NOW, build=lambda *_: FakeModel()).created == 0


def test_approve_places_bet_with_kelly_under_the_ceiling(world):
    factory, (user_id, _) = world
    with factory() as db:
        register(db, user_id, "aprovado")
        user = db.get(User, user_id)
        signals.generate(db, user, NOW, build=lambda *_: FakeModel())
        signal = db.query(Signal).one()
        bet = signals.approve(db, user, signal, NOW + timedelta(minutes=1), "paper")
        # Kelly cheio 0,2 / 1,0 = 20%; 1/4 = 5% -> teto de 1% da banca.
        assert bet.stake == 10.0 and bet.origin == "signal" and bet.signal_id == signal.id
        assert signal.status == "approved"
        with pytest.raises(paper_betting.BettingError):
            signals.approve(db, user, signal, NOW, "paper")


def test_approve_vetoes_when_odds_dropped(world):
    factory, (user_id, match_id) = world
    with factory() as db:
        register(db, user_id, "aprovado")
        user = db.get(User, user_id)
        signals.generate(db, user, NOW, build=lambda *_: FakeModel())
        run = OddsSnapshotRun(captured_at=NOW + timedelta(minutes=2), league="EPL", events=1, linked=1, unmatched=[])
        db.add(run)
        db.flush()
        for selection, price in {"home": 1.9, "draw": 3.5, "away": 4.1}.items():
            db.add(
                OddsSnapshot(
                    run_id=run.id,
                    captured_at=run.captured_at,
                    match_id=match_id,
                    bookmaker="market_avg",
                    market="1x2",
                    line=0.0,
                    selection=selection,
                    price=price,
                    books=6,
                )
            )
        db.commit()
        signal = db.query(Signal).one()
        with pytest.raises(paper_betting.BettingError) as error:
            signals.approve(db, user, signal, NOW + timedelta(minutes=3), "paper")
        assert error.value.code == "odds_dropped" and signal.status == "vetoed"
        assert db.query(PaperBet).count() == 0


def test_risk_veto_marks_signal_vetoed(world):
    factory, (user_id, _) = world
    with factory() as db:
        register(db, user_id, "aprovado")
        user = db.get(User, user_id)
        signals.generate(db, user, NOW, build=lambda *_: FakeModel())
        paper_betting.set_kill_switch(db, paper_betting.get_bankroll(db, user_id), True, NOW)
        signal = db.query(Signal).one()
        with pytest.raises(paper_betting.BetVetoedError):
            signals.approve(db, user, signal, NOW + timedelta(minutes=1), "paper")
        assert signal.status == "vetoed" and "Parar tudo" in signal.veto_reasons[0]


def test_reject_and_expire(world):
    factory, (user_id, _) = world
    with factory() as db:
        register(db, user_id, "aprovado")
        user = db.get(User, user_id)
        signals.generate(db, user, NOW, build=lambda *_: FakeModel())
        signal = db.query(Signal).one()
        signals.expire(db, user_id, NOW + timedelta(hours=6))  # o jogo começou
        assert signal.status == "expired"
        with pytest.raises(paper_betting.BettingError):
            signals.reject(db, signal, NOW)


def test_controls_never_become_components(world):
    factory, (user_id, _) = world
    with factory() as db:
        register(db, user_id, "aprovado", kind="control")
        assert signals.approved_components(db, user_id) == []
