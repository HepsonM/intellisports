"""Fase 8: Modo Automático no papel, notificações e monitor de drift dos componentes."""

from datetime import timedelta

from cryptography.fernet import Fernet

from intellisports.config import Settings
from intellisports.models import ComponentStatus, Match, Notification, PaperBet, Signal, User
from intellisports.services import automation, notifications, paper_betting, signals
from tests.test_signals import NOW, FakeModel, register, world  # noqa: F401 (fixture reaproveitada)

APP = Settings(
    _env_file=None,
    database_url="sqlite://",
    jwt_secret="j" * 40,
    credentials_encryption_key=Fernet.generate_key().decode(),
)


def with_signal(db, user_id):
    trial = register(db, user_id, "aprovado")
    signals.generate(db, db.get(User, user_id), NOW, build=lambda *_: FakeModel())
    return trial


def test_auto_mode_approves_through_the_risk_agent(world):  # noqa: F811
    factory, (user_id, _) = world
    with factory() as db:
        with_signal(db, user_id)
        assert automation.run_auto(db, APP, NOW + timedelta(minutes=1)) == 0  # desligado: nada acontece
        automation.set_auto_mode(db, user_id, True, NOW)
        assert automation.run_auto(db, APP, NOW + timedelta(minutes=1)) == 1
        bet = db.query(PaperBet).one()
        assert bet.origin == "signal" and bet.stake == 10.0  # teto de 1%, mesmo no automático
        assert db.query(Signal).one().status == "approved"
        titles = [n.title for n in db.query(Notification)]
        assert "Modo Automático ligado" in titles and "Aposta registrada pelo Modo Automático" in titles


def test_auto_mode_respects_kill_switch(world):  # noqa: F811
    factory, (user_id, _) = world
    with factory() as db:
        with_signal(db, user_id)
        automation.set_auto_mode(db, user_id, True, NOW)
        paper_betting.set_kill_switch(db, paper_betting.get_bankroll(db, user_id), True, NOW)
        assert automation.run_auto(db, APP, NOW + timedelta(minutes=1)) == 0
        assert db.query(PaperBet).count() == 0 and db.query(Signal).one().status == "pending"


def test_settlement_and_muting_notifications(world):  # noqa: F811
    factory, (user_id, match_id) = world
    with factory() as db:
        with_signal(db, user_id)
        automation.set_auto_mode(db, user_id, True, NOW)
        notifications.settings_for(db, user_id).muted_kinds = ["risk"]
        db.commit()
        automation.run_auto(db, APP, NOW + timedelta(minutes=1))
        match = db.get(Match, match_id)
        match.status, match.home_goals, match.away_goals = "finished", 1, 0
        db.commit()
        paper_betting.settle(db, user_id, NOW + timedelta(hours=8))
        db.commit()
        kinds = [n.kind for n in db.query(Notification)]
        assert "bet" in kinds and kinds.count("bet") == 2  # registrada + liquidada
        assert notifications.unread_count(db, user_id) == len(kinds)
        notifications.mark_all_read(db, user_id, NOW)
        assert notifications.unread_count(db, user_id) == 0


def test_drift_disables_component_after_two_bad_checks(world, monkeypatch):  # noqa: F811
    factory, (user_id, _) = world
    with factory() as db:
        trial = register(db, user_id, "aprovado")
        monkeypatch.setattr(automation, "recent_clv", lambda *_: [-0.02] * 35)
        automation.check_components(db, NOW)
        assert db.get(ComponentStatus, trial.id).worse_streak == 1
        automation.check_components(db, NOW + timedelta(hours=1))  # antes de 24 h: não verifica de novo
        assert db.get(ComponentStatus, trial.id).worse_streak == 1
        automation.check_components(db, NOW + timedelta(days=1, minutes=1))
        assert db.get(ComponentStatus, trial.id).status == "disabled"
        assert signals.approved_components(db, user_id) == []  # desligado não gera sinal
        assert any(n.kind == "ml" for n in db.query(Notification))
        automation.reenable(db, user_id, trial.id, NOW + timedelta(days=2))
        assert len(signals.approved_components(db, user_id)) == 1


def test_drift_waits_for_enough_bets(world, monkeypatch):  # noqa: F811
    factory, (user_id, _) = world
    with factory() as db:
        trial = register(db, user_id, "aprovado")
        monkeypatch.setattr(automation, "recent_clv", lambda *_: [-0.05] * 10)
        for day in range(3):
            automation.check_components(db, NOW + timedelta(days=day))
        assert db.get(ComponentStatus, trial.id).status == "active"


def test_api(client, auth_headers):
    body = client.get("/api/notifications", headers=auth_headers).json()
    assert body["unread"] == 0 and {k["id"] for k in body["kinds"]} >= {"alert", "bet", "risk", "ml"}
    on = client.post("/api/betting/bankroll/auto-mode", json={"active": True}, headers=auth_headers).json()
    assert on["auto_mode"] is True
    body = client.get("/api/notifications", headers=auth_headers).json()
    assert body["unread"] == 1 and body["items"][0]["title"] == "Modo Automático ligado"
    muted = client.put(
        "/api/notifications/settings", json={"muted_kinds": ["risk"], "browser": True}, headers=auth_headers
    ).json()
    assert muted["browser"] is True and next(k for k in muted["kinds"] if k["id"] == "risk")["muted"]
    assert (
        client.put(
            "/api/notifications/settings", json={"muted_kinds": ["xyz"], "browser": False}, headers=auth_headers
        ).status_code
        == 422
    )
    assert client.post("/api/notifications/read-all", headers=auth_headers).json()["unread"] == 0
    assert client.get("/api/betting/components", headers=auth_headers).json() == []
