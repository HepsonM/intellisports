"""Banca fictícia de ponta a ponta: registro com a odd da foto, veto, liquidação, pausa por queda, revisão e CLV."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.config import RealBettingForbiddenError
from intellisports.models import (
    Bankroll,
    Match,
    OddsQuote,
    OddsSnapshot,
    OddsSnapshotRun,
    PaperBet,
    RiskEvent,
    Team,
    User,
)
from intellisports.services import paper_betting as pb

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)


@pytest.fixture
def world(session_factory):
    """Um usuário e 20 jogos futuros, cada um com uma foto de odds de 5 minutos atrás."""
    with session_factory() as db:
        user = User(email="b@exemplo.com", password_hash="x", adult_confirmed_at=NOW)
        teams = [Team(country="England", name=f"T{i}") for i in range(40)]
        db.add_all([user, *teams])
        db.flush()
        run = OddsSnapshotRun(
            captured_at=NOW - timedelta(minutes=5),
            league="EPL",
            events=20,
            linked=20,
            unmatched=[],
            credits_remaining=400,
        )
        db.add(run)
        db.flush()
        match_ids = []
        for i in range(20):
            match = Match(
                league="EPL",
                season="2026/27",
                kickoff_utc=NOW + timedelta(hours=3 + i),
                home_team_id=teams[2 * i].id,
                away_team_id=teams[2 * i + 1].id,
                status="scheduled",
                source="football_data_org",
            )
            db.add(match)
            db.flush()
            match_ids.append(match.id)
            for selection, price in {"home": 2.0, "draw": 3.4, "away": 3.9}.items():
                db.add(
                    OddsSnapshot(
                        run_id=run.id,
                        captured_at=run.captured_at,
                        match_id=match.id,
                        bookmaker="market_avg",
                        market="1x2",
                        line=0.0,
                        selection=selection,
                        price=price,
                        books=8,
                    )
                )
        db.commit()
        user_id = user.id
    return session_factory, user_id, match_ids


def bet_on(match_id: int, selection: str = "home") -> pb.BetRequest:
    return pb.BetRequest(match_id, "1x2", 0.0, selection)


def finish(db, match_id: int, home: int, away: int) -> None:
    match = db.get(Match, match_id)
    match.status, match.home_goals, match.away_goals = "finished", home, away
    db.commit()


def test_bet_uses_snapshot_odd_and_flat_stake(world):
    factory, user_id, ids = world
    with factory() as db:
        user = db.get(User, user_id)
        bet = pb.place(db, user, bet_on(ids[0]), NOW, "paper")
        assert bet.odd == 2.0 and bet.stake == 10.0 and bet.price_source == "market_avg"
        assert bet.origin == "manual" and bet.status == "open"
        assert all(c["ok"] for c in bet.risk_checks)
        assert db.get(Bankroll, user_id).initial == 1000.0  # criada na primeira consulta


def test_real_mode_is_refused_even_here(world):
    factory, user_id, ids = world
    with factory() as db, pytest.raises(RealBettingForbiddenError):
        pb.place(db, db.get(User, user_id), bet_on(ids[0]), NOW, "real")
    with factory() as db:
        assert db.query(PaperBet).count() == 0


def test_veto_is_logged_and_nothing_is_stored(world):
    factory, user_id, ids = world
    with factory() as db:
        user = db.get(User, user_id)
        pb.place(db, user, bet_on(ids[0]), NOW, "paper")
        with pytest.raises(pb.BetVetoedError) as vetoed:
            pb.place(db, user, bet_on(ids[0], "away"), NOW, "paper")  # mesmo mercado, mesmo jogo
        assert "Já existe uma aposta neste mercado" in vetoed.value.decision.reasons[0]
        assert db.query(PaperBet).count() == 1
        assert db.query(RiskEvent).filter_by(kind="veto").count() == 1


def test_stale_snapshot_is_refused(world):
    factory, user_id, ids = world
    with factory() as db, pytest.raises(pb.BetVetoedError) as vetoed:
        pb.place(db, db.get(User, user_id), bet_on(ids[0]), NOW + timedelta(minutes=40), "paper")
    assert vetoed.value.decision.checks[-1].name == "odds_age"


def test_missing_line_in_snapshot(world):
    factory, user_id, ids = world
    with factory() as db, pytest.raises(pb.BettingError) as error:
        pb.place(db, db.get(User, user_id), pb.BetRequest(ids[0], "ou", 2.5, "over"), NOW, "paper")
    assert error.value.code == "no_odds"


def test_settlement_win_loss_and_cancelled(world):
    factory, user_id, ids = world
    with factory() as db:
        user = db.get(User, user_id)
        for match_id in ids[:3]:
            pb.place(db, user, bet_on(match_id), NOW, "paper")
        finish(db, ids[0], 2, 0)  # ganhou: 10 × (2,0 − 1) = +10
        finish(db, ids[1], 0, 1)  # perdeu: −10
        db.get(Match, ids[2]).status = "cancelled"  # devolvida
        db.commit()
        assert pb.settle(db, user_id, NOW + timedelta(hours=6)) == 3
        bets = {b.match_id: b for b in db.query(PaperBet)}
        assert (bets[ids[0]].outcome, bets[ids[0]].profit) == ("ganhou", 10.0)
        assert (bets[ids[1]].outcome, bets[ids[1]].profit) == ("perdeu", -10.0)
        assert (bets[ids[2]].status, bets[ids[2]].profit) == ("void", 0.0)
        assert pb.balance(db, db.get(Bankroll, user_id)) == 1000.0
        assert pb.settle(db, user_id, NOW + timedelta(hours=7)) == 0  # nada liquida duas vezes


def test_daily_stop_blocks_new_bets_until_midnight(world):
    factory, user_id, ids = world
    with factory() as db:
        user = db.get(User, user_id)
        for match_id in ids[:3]:
            pb.place(db, user, bet_on(match_id), NOW, "paper")
        for match_id in ids[:3]:
            finish(db, match_id, 0, 2)  # três perdas de R$ 10 = 3% da banca
        later = NOW + timedelta(minutes=10)
        decision, *_ = pb.evaluate(db, user, bet_on(ids[5]), later)
        assert not decision.approved and decision.checks[-1].name == "daily_loss"


def test_drawdown_pause_review_after_cooldown_and_limits_only_tighten(world, monkeypatch):
    factory, user_id, ids = world
    with factory() as db:
        user = db.get(User, user_id)
        bankroll = pb.get_bankroll(db, user_id)
        # Limite de queda apertado para 1,5%: duas derrotas (R$ 10 e R$ 9,90) somam 1,99%.
        pb.update_limits(db, user, bankroll, {"drawdown": 0.015}, NOW)
        for match_id in ids[:2]:
            pb.place(db, user, bet_on(match_id), NOW, "paper")
            finish(db, match_id, 0, 1)
        pb.settle(db, user_id, NOW + timedelta(hours=5))
        bankroll = db.get(Bankroll, user_id)
        assert bankroll.drawdown_paused_at is not None
        assert db.query(RiskEvent).filter_by(kind="drawdown_pause").count() == 1

        # Afrouxar durante a pausa seria contornar a pausa; apertar continua permitido.
        with pytest.raises(pb.BettingError) as error:
            pb.update_limits(db, user, bankroll, {"drawdown": 0.15}, NOW + timedelta(hours=6))
        assert error.value.code == "paused"
        pb.update_limits(db, user, bankroll, {"drawdown": 0.015, "daily_loss": 0.02}, NOW + timedelta(hours=6))

        with pytest.raises(pb.BettingError) as error:
            pb.review_drawdown(db, user, bankroll, NOW + timedelta(days=2))
        assert error.value.code == "too_soon"
        pb.review_drawdown(db, user, bankroll, NOW + timedelta(days=8))
        assert bankroll.drawdown_paused_at is None and bankroll.peak_balance == pytest.approx(980.1)


def test_initial_bankroll_only_before_first_bet(world):
    factory, user_id, ids = world
    with factory() as db:
        user = db.get(User, user_id)
        bankroll = pb.get_bankroll(db, user_id)
        with pytest.raises(pb.BettingError):
            pb.set_initial(db, bankroll, 50.0, NOW)
        pb.set_initial(db, bankroll, 500.0, NOW)
        assert pb.place(db, user, bet_on(ids[0]), NOW, "paper").stake == 5.0
        with pytest.raises(pb.BettingError) as error:
            pb.set_initial(db, bankroll, 2000.0, NOW)
        assert error.value.code == "has_bets"


def test_kill_switch_blocks_and_is_logged(world):
    factory, user_id, ids = world
    with factory() as db:
        user = db.get(User, user_id)
        pb.set_kill_switch(db, pb.get_bankroll(db, user_id), True, NOW)
        with pytest.raises(pb.BetVetoedError):
            pb.place(db, user, bet_on(ids[0]), NOW, "paper")
        pb.set_kill_switch(db, pb.get_bankroll(db, user_id), False, NOW)
        assert pb.place(db, user, bet_on(ids[0]), NOW, "paper").stake == 10.0
        kinds = [e.kind for e in db.query(RiskEvent).order_by(RiskEvent.id)]
        assert kinds == ["kill_switch_on", "veto", "kill_switch_off"]


def test_voluntary_pause_blocks_paper_bets(world):
    factory, user_id, ids = world
    with factory() as db:
        user = db.get(User, user_id)
        user.paused_until = NOW + timedelta(days=3)
        db.commit()
        with pytest.raises(pb.BetVetoedError) as vetoed:
            pb.place(db, user, bet_on(ids[0]), NOW, "paper")
        assert vetoed.value.decision.checks[-1].name == "voluntary_pause"


def test_clv_against_each_closing_reference(world):
    factory, user_id, ids = world
    with factory() as db:
        user = db.get(User, user_id)
        bet = pb.place(db, user, bet_on(ids[0]), NOW, "paper")
        match = db.get(Match, ids[0])
        assert pb.closing_clv(db, bet, match) == {}  # sem fechamento importado ainda
        closing = {"pinnacle": (1.85, 3.70, 4.60), "market_avg": (1.80, 3.50, 4.40)}
        for bookmaker, (home, draw, away) in closing.items():
            for selection, price in (("home", home), ("draw", draw), ("away", away)):
                db.add(
                    OddsQuote(
                        match_id=match.id,
                        kickoff_utc=match.kickoff_utc,
                        source="oddspapi",
                        bookmaker=bookmaker,
                        market="1x2",
                        line=0.0,
                        selection=selection,
                        phase="closing",
                        price=price,
                    )
                )
        db.commit()
        clv = pb.closing_clv(db, bet, match)
        implied = [1 / 1.85, 1 / 3.70, 1 / 4.60]
        fair_home = implied[0] / sum(implied)
        assert clv["pinnacle"] == pytest.approx(2.0 * fair_home - 1)
        assert clv["pinnacle"] > 0  # apostou a 2,00 e fechou a 1,85: bateu o fechamento
        assert set(clv) == {"pinnacle", "market_avg"}
