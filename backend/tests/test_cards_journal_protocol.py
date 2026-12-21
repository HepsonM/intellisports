"""Pré-registro do Diário de cartões: calibração congelada no registro, amostra só depois dele e avaliação única."""

from datetime import UTC, datetime, timedelta
from itertools import count

from intellisports.evaluation import trials
from intellisports.models import CalibrationShift, Match, PreliveJournalEntry, Team, User
from intellisports.services import calibration
from intellisports.services import cards_journal_protocol as study

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
_TEAMS = count()


def _user(db):
    user = User(email="cartoes@example.com", password_hash="x", adult_confirmed_at=NOW)
    db.add(user)
    db.commit()
    return user


def _shift(db, market, c, b, when):
    db.add(CalibrationShift(market=market, fitted_at=when, samples=400, shift=c, slope=b, model_mean=0.5,
                            real_mean=0.5, market_mean=0.5, brier_model=0.25, brier_fixed=0.25,
                            brier_market=0.25))  # fmt: skip
    db.commit()


def _match(db, kickoff):
    k = next(_TEAMS)
    home, away = Team(country="England", name=f"A{k}"), Team(country="England", name=f"B{k}")
    db.add_all([home, away])
    db.flush()
    match = Match(league="EPL", season="2026/27", kickoff_utc=kickoff, home_team_id=home.id, away_team_id=away.id,
                  status="finished", source="football_data_org")  # fmt: skip
    db.add(match)
    db.flush()
    return match


def _entry(db, decided, profit, prob=0.47, market="cards_ah", settled=True):
    match = _match(db, decided + timedelta(minutes=70))
    db.add(PreliveJournalEntry(match_id=match.id, market=market, line=-0.5, side="home", selection_label="x",
                               odd=2.10, book="pinnacle", model=prob + 0.06, market_prob=prob, edge=0.06,
                               kickoff=match.kickoff_utc, decided_at=decided, profit=profit,
                               settled_at=decided + timedelta(hours=4) if settled else None))  # fmt: skip
    db.commit()


def test_register_freezes_the_card_calibration_and_counts_in_n(session_factory):
    with session_factory() as db:
        user = _user(db)
        _shift(db, "cards_ah", 0.01, 1.0, NOW - timedelta(days=1))
        _shift(db, "home_cards", -0.07, 0.43, NOW - timedelta(days=1))
        before = trials.trial_count(db, user.id)
        assert study.register(db, user.id, NOW)
        assert not study.register(db, user.id, NOW)  # uma vez só
        assert trials.trial_count(db, user.id) == before + 1
        _shift(db, "cards_ah", 0.30, 0.2, NOW + timedelta(days=1))  # a calibração contínua muda depois
        frozen = study.frozen_table(db)
        assert frozen is not None
        assert frozen["cards_ah"] == (0.01, 1.0) and frozen["home_cards"] == (-0.07, 0.43)
        assert frozen["away_cards"] == (0.0, 1.0)  # sem ajuste próprio nem da família: sem correção
        assert calibration.corrections(db)["cards_ah"] == (0.30, 0.2)  # os outros mercados seguem a contínua


def test_no_frozen_table_without_registration(session_factory):
    with session_factory() as db:
        assert study.frozen_table(db) is None
        assert study.run(db, NOW) == "não registrado"


def test_only_entries_after_registration_count_and_pushes_stay_out(session_factory):
    with session_factory() as db:
        user = _user(db)
        study.register(db, user.id, NOW)
        _entry(db, NOW - timedelta(hours=2), 1.1)  # antes do registro: fora
        _entry(db, NOW + timedelta(hours=1), 1.1)
        _entry(db, NOW + timedelta(hours=2), 0.0)  # devolvida: fora
        _entry(db, NOW + timedelta(hours=3), -1.0)
        _entry(db, NOW + timedelta(hours=4), None, settled=False)
        _entry(db, NOW + timedelta(hours=5), 0.9, market="corners_ah")  # outra família: fora
        sec = study.section(db, user.id)
        assert sec["registered"] and sec["collected"] == 2 and sec["pending"] == 1
        assert study.run(db, NOW + timedelta(days=1)) == f"2 de {study.TARGET}"


def test_evaluation_needs_hits_above_the_house_and_profit():
    class R:
        def __init__(self, profit, prob=0.47):
            self.profit, self.market_prob, self.match_id, self.clv, self.clv5 = profit, prob, id(self), None, None

    good = [R(1.1) for _ in range(180)] + [R(-1.0) for _ in range(120)]  # 60% contra 47%
    out = study.evaluate(good, complete=True)
    assert out["verdict"] == "approved" and out["p_value"] < 0.05 and out["wins"] == 180
    luck = [R(1.1) for _ in range(146)] + [R(-1.0) for _ in range(154)]  # 48,7% contra 47%: dentro do ruído
    assert study.evaluate(luck, complete=True)["verdict"] == "rejected"
    loss = [R(0.5, prob=0.5) for _ in range(170)] + [R(-1.0, prob=0.5) for _ in range(130)]  # acerta, mas perde
    assert study.evaluate(loss, complete=True)["verdict"] == "rejected"
    assert study.evaluate(good[:50], complete=False)["verdict"] == "inconclusive"


def test_run_freezes_the_result_once_at_the_target(session_factory):
    with session_factory() as db:
        user = _user(db)
        study.register(db, user.id, NOW)
        for i in range(study.TARGET):
            _entry(db, NOW + timedelta(minutes=10 * (i + 1)), 1.1 if i % 10 < 6 else -1.0)
        assert study.run(db, NOW + timedelta(days=60)) == "avaliado: approved"
        assert study.run(db, NOW + timedelta(days=61)) == "encerrado"
        assert study.frozen_table(db) is None  # encerrado: a calibração dos cartões volta à contínua
