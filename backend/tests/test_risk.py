"""Agente de Risco da banca (regra 4): vetos, pausas, Kelly fracionado, teto de 1% e exposição."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from intellisports.risk_limits import RiskLimitError, UserRiskLimits
from intellisports.services import risk

NOW = datetime(2026, 11, 28, 15, 0, tzinfo=UTC)  # 12:00 em Brasília
STATE = risk.BankrollState(balance=1000.0, peak=1000.0, day_start_balance=1000.0, open_stakes=0.0, now=NOW)
PROPOSAL = risk.BetProposal(
    match_id=1,
    market="1x2",
    line=0.0,
    selection="home",
    odd=2.10,
    kickoff_utc=NOW + timedelta(hours=3),
    odds_captured_at=NOW - timedelta(minutes=5),
)


def failed(decision: risk.RiskDecision) -> str:
    assert not decision.approved and decision.stake == 0
    return decision.checks[-1].name


def test_manual_bet_is_flat_one_percent_of_current_balance():
    decision = risk.evaluate(PROPOSAL, STATE)
    assert decision.approved and decision.stake == 10.0
    assert all(c.ok for c in decision.checks)


def test_stake_shrinks_after_losses_never_grows():
    # Proibido "recuperar perdas": depois de perder, 1% de uma banca menor é uma aposta menor.
    after_loss = replace(STATE, balance=950.0, day_start_balance=960.0)
    assert risk.evaluate(PROPOSAL, after_loss).stake == 9.5


def test_kelly_quarter_and_one_percent_ceiling():
    # p = 0,52 à odd 2,10: valor esperado 9,2%; Kelly cheio 0,092 / 1,10 = 8,36%; 1/4 = 2,09% -> teto de 1%.
    strong = replace(PROPOSAL, expected_profit=0.52 * 2.10 - 1)
    assert risk.evaluate(strong, STATE).stake == 10.0
    # Valor de 1%: Kelly cheio 0,01 / 1,10 = 0,909%; 1/4 = 0,227% de R$ 1.000 = R$ 2,27.
    weak = replace(PROPOSAL, expected_profit=0.01)
    assert risk.evaluate(weak, STATE).stake == pytest.approx(2.27, abs=0.01)


def test_no_positive_value_means_no_bet():
    assert failed(risk.evaluate(replace(PROPOSAL, expected_profit=-0.02), STATE)) == "kelly"
    assert failed(risk.evaluate(replace(PROPOSAL, expected_profit=0.0), STATE)) == "kelly"


def test_kill_switch_vetoes_first():
    decision = risk.evaluate(PROPOSAL, replace(STATE, kill_switch=True))
    assert failed(decision) == "kill_switch" and len(decision.checks) == 1


def test_voluntary_pause_vetoes_until_it_ends():
    paused = replace(STATE, voluntary_pause_until=NOW + timedelta(days=1))
    assert failed(risk.evaluate(PROPOSAL, paused)) == "voluntary_pause"
    over = replace(STATE, voluntary_pause_until=NOW - timedelta(minutes=1))
    assert risk.evaluate(PROPOSAL, over).approved


def test_daily_loss_limit_pauses_until_midnight_in_brasilia():
    stopped = replace(STATE, balance=970.0, day_start_balance=1000.0, peak=1000.0)  # perdeu 3% hoje
    decision = risk.evaluate(PROPOSAL, stopped)
    assert failed(decision) == "daily_loss"
    assert "29/11 às 00:00" in decision.reasons[0]
    # No dia seguinte, o saldo de abertura é o novo saldo: a perda do dia volta a zero.
    next_day = replace(stopped, day_start_balance=970.0, now=NOW + timedelta(days=1))
    next_proposal = replace(PROPOSAL, kickoff_utc=NOW + timedelta(days=1, hours=3), odds_captured_at=next_day.now)
    assert risk.evaluate(next_proposal, next_day).approved


def test_drawdown_limit_and_persisted_pause():
    deep = replace(STATE, balance=850.0, day_start_balance=850.0, peak=1000.0)  # 15% abaixo do pico
    assert failed(risk.evaluate(PROPOSAL, deep)) == "drawdown"
    # A pausa gravada continua valendo mesmo se o saldo se recuperar com apostas que já estavam abertas.
    recovered = replace(STATE, drawdown_paused_at=NOW - timedelta(days=2))
    decision = risk.evaluate(PROPOSAL, recovered)
    assert failed(decision) == "drawdown_pause"
    assert "disponível a partir de" in decision.reasons[0]


def test_user_limits_can_only_be_tighter():
    tighter = UserRiskLimits(daily_loss=0.02, stake_fraction=0.005)
    assert failed(risk.evaluate(PROPOSAL, replace(STATE, balance=979.0, day_start_balance=1000.0), tighter)) == (
        "daily_loss"
    )
    assert risk.evaluate(PROPOSAL, STATE, tighter).stake == 5.0
    with pytest.raises(RiskLimitError):
        UserRiskLimits(stake_fraction=0.02)
    assert tighter.loosened_from(UserRiskLimits(daily_loss=0.01, stake_fraction=0.005)) == ["daily_loss"]
    assert UserRiskLimits(min_odds=1.5).loosened_from(UserRiskLimits(min_odds=1.6)) == ["min_odds"]
    assert UserRiskLimits().loosened_from(UserRiskLimits()) == []


def test_match_must_not_have_started():
    assert failed(risk.evaluate(replace(PROPOSAL, kickoff_utc=NOW), STATE)) == "kickoff"


def test_odds_must_be_recent():
    stale = replace(PROPOSAL, odds_captured_at=NOW - timedelta(minutes=31))
    decision = risk.evaluate(stale, STATE)
    assert failed(decision) == "odds_age" and "atualize as odds" in decision.reasons[0]
    assert risk.evaluate(replace(PROPOSAL, odds_captured_at=NOW - timedelta(minutes=30)), STATE).approved


@pytest.mark.parametrize(("odd", "ok"), [(1.39, False), (1.40, True), (5.00, True), (5.01, False)])
def test_odds_range(odd, ok):
    assert risk.evaluate(replace(PROPOSAL, odd=odd), STATE).approved is ok


def test_one_bet_per_market_per_match():
    taken = replace(STATE, taken_markets=frozenset({(1, "1x2")}))
    assert failed(risk.evaluate(PROPOSAL, taken)) == "one_per_market"
    assert risk.evaluate(replace(PROPOSAL, market="ou", line=2.5, selection="over"), taken).approved


def test_exposure_reduces_stake_then_vetoes():
    # Limite de 5%: com R$ 45 abertos, sobram R$ 5 para a próxima aposta.
    almost_full = replace(STATE, open_stakes=45.0)
    decision = risk.evaluate(PROPOSAL, almost_full)
    assert decision.approved and decision.stake == 5.0 and "reduzida" in decision.checks[-1].detail
    full = replace(STATE, open_stakes=49.5)
    decision = risk.evaluate(PROPOSAL, full)
    assert failed(decision) == "stake" and "exposição máxima" in decision.reasons[0]


def test_account_checks_show_the_full_picture():
    checks = risk.account_checks(replace(STATE, kill_switch=True, open_stakes=20.0), UserRiskLimits())
    names = {c.name: c.ok for c in checks}
    assert names == {
        "kill_switch": False,
        "voluntary_pause": True,
        "daily_loss": True,
        "drawdown": True,
        "exposure": True,
    }
