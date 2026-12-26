"""Aviso pessoal no WhatsApp (Stevo): o que sai, uma vez só, e o que fica para a próxima volta."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.models import (
    AlertEvent,
    AlertRule,
    LiveEvent,
    LiveSnapshot,
    Match,
    PreliveJournalEntry,
    Team,
    User,
    WhatsappSent,
)
from intellisports.services import connections, whatsapp
from intellisports.services.http import HttpNetworkError, HttpResponse

KICKOFF = datetime(2026, 12, 26, 15, 0, tzinfo=UTC)
VALUES = {"api_key": "stevo_sk_teste1234", "instance_id": "3f2a1b4c-0000-4000-8000-123456789abc", "to": "5511999999999"}


@pytest.fixture
def world(session_factory, monkeypatch):
    monkeypatch.setattr(whatsapp, "load_values", lambda db, settings, provider: VALUES)
    with session_factory() as db:
        user = User(email="w@exemplo.com", password_hash="x", adult_confirmed_at=KICKOFF)
        home, away = Team(country="England", name="Bolton"), Team(country="England", name="Burnley")
        db.add_all([user, home, away])
        db.flush()
        match = Match(
            league="ELC",
            season="2026/27",
            kickoff_utc=KICKOFF,
            home_team_id=home.id,
            away_team_id=away.id,
            status="finished",
            source="api_football",
            home_goals=1,
            away_goals=0,
        )
        db.add(match)
        db.flush()
        for minute in range(1, 91):
            at = KICKOFF + timedelta(minutes=minute + (15 if minute > 45 else 0))
            db.add(
                LiveSnapshot(
                    source="api_football",
                    match_id=match.id,
                    captured_at=at,
                    status="1H" if minute <= 45 else ("FT" if minute == 90 else "2H"),
                    minute=minute,
                    extra=None,
                    home_goals=1 if minute >= 72 else 0,
                    away_goals=0,
                    stats={"home": {}, "away": {}},
                )
            )
        db.add(
            LiveEvent(
                source="api_football",
                match_id=match.id,
                minute=72,
                extra=0,
                side="home",
                type="Goal",
                detail="Normal Goal",
                player="X",
                seen_at=KICKOFF + timedelta(minutes=88),
            )
        )
        rule = AlertRule(
            user_id=user.id, created_at=KICKOFF, name="Hack teste", hypothesis="h" * 12, config={}, active=True
        )
        db.add(rule)
        db.commit()
        return session_factory, rule.id, match.id


class Recorder:
    def __init__(self, status: int = 201, fail: bool = False) -> None:
        self.calls: list[tuple[str, dict, dict]] = []
        self.status, self.fail = status, fail

    def __call__(self, url, body, headers=None):
        if self.fail:
            raise HttpNetworkError
        self.calls.append((url, body, headers or {}))
        return HttpResponse(self.status, {"data": {"sent": True}}, {})


def _alert(db, rule_id, match_id, minute=55):
    event = AlertEvent(
        rule_id=rule_id,
        match_id=match_id,
        at=KICKOFF + timedelta(minutes=minute + 15),
        minute=minute,
        home_goals=0,
        away_goals=0,
        message="",
        side="home",
        market="next_goal_side",
        odd=2.2,
        fair=0.4,
    )
    db.add(event)
    db.commit()
    return event


def test_live_entry_goes_once_then_the_result(world, settings):
    factory, rule_id, match_id = world
    send = Recorder()
    with factory() as db:
        event = _alert(db, rule_id, match_id)
        now = event.at + timedelta(minutes=1)
        assert whatsapp.run(db, settings, now, send=send, sleep=lambda s: None) == 1
        url, body, headers = send.calls[0]
        assert url.endswith(f"/instances/{VALUES['instance_id']}/messages")
        assert body["to"] == VALUES["to"] and headers["Authorization"] == f"Bearer {VALUES['api_key']}"
        assert "Bolton 0 × 0 Burnley · 55'" in body["text"] and "@ 2,20" in body["text"]
        assert "não é recomendação" in body["text"]
        assert headers["Idempotency-Key"].startswith("intellisports-")
        # A mesma entrada não sai de novo; o resultado (gol do Bolton aos 72') sai na volta seguinte.
        assert whatsapp.run(db, settings, now, send=send, sleep=lambda s: None) == 1
        assert "Ganhou" in send.calls[1][1]["text"] and "+1,20 u" in send.calls[1][1]["text"]
        assert whatsapp.run(db, settings, now, send=send, sleep=lambda s: None) == 0
        assert len(send.calls) == 2


def test_old_entries_are_not_sent_nor_their_results(world, settings):
    factory, rule_id, match_id = world
    send = Recorder()
    with factory() as db:
        event = _alert(db, rule_id, match_id)
        assert whatsapp.run(db, settings, event.at + timedelta(hours=2), send=send, sleep=lambda s: None) == 0
        assert send.calls == []


def test_journal_entries_go_in_one_summary(world, settings):
    factory, _, match_id = world
    send = Recorder()
    decided = KICKOFF - timedelta(minutes=70)
    with factory() as db:
        for market, label in (("cards_ah", "Mandante +1"), ("corners_ah", "Visitante 0")):
            db.add(
                PreliveJournalEntry(
                    match_id=match_id,
                    market=market,
                    line=1.0,
                    side="home",
                    selection_label=label,
                    odd=1.8,
                    book="pinnacle",
                    model=0.6,
                    market_prob=0.55,
                    edge=0.05,
                    kickoff=KICKOFF,
                    decided_at=decided,
                )
            )
        db.commit()
        assert whatsapp.run(db, settings, decided + timedelta(seconds=30), send=send, sleep=lambda s: None) == 1
        text = send.calls[0][1]["text"]
        assert "2 entradas registradas" in text and "Bolton +1" in text and "Burnley 0" in text
        assert db.query(WhatsappSent).filter(WhatsappSent.key.like("journal:%")).count() == 2


def test_refused_is_noted_once_and_network_failure_waits(world, settings):
    factory, rule_id, match_id = world
    with factory() as db:
        event = _alert(db, rule_id, match_id)
        now = event.at + timedelta(minutes=1)
        assert whatsapp.run(db, settings, now, send=Recorder(fail=True), sleep=lambda s: None) == 0
        assert db.get(WhatsappSent, f"alert:{event.id}") is None  # rede: tenta na próxima volta
        assert whatsapp.run(db, settings, now, send=Recorder(status=401), sleep=lambda s: None) == 0
        row = db.get(WhatsappSent, f"alert:{event.id}")
        assert row is not None and row.ok is False  # chave recusada: anotada, não repete
        again = Recorder()
        assert whatsapp.run(db, settings, now, send=again, sleep=lambda s: None) == 0 and again.calls == []


def test_nothing_happens_without_the_connection(world, settings, monkeypatch):
    factory, rule_id, match_id = world
    monkeypatch.setattr(whatsapp, "load_values", lambda db, settings, provider: None)
    send = Recorder()
    with factory() as db:
        event = _alert(db, rule_id, match_id)
        assert whatsapp.run(db, settings, event.at, send=send, sleep=lambda s: None) == 0 and send.calls == []


def test_stevo_fields_are_validated():
    provider = connections.PROVIDERS[connections.STEVO]
    connections.validate_fields(provider, VALUES)
    connections.validate_fields(provider, {**VALUES, "to": "120363012345678901@g.us"})
    for bad in ({"api_key": "sk-qualquer"}, {"instance_id": "paroquia-santa-clara"}, {"to": "+55 11 99999-9999"}):
        with pytest.raises(ValueError):
            connections.validate_fields(provider, {**VALUES, **bad})


def test_stevo_test_reports_disconnected_instance():
    def fetch(url, headers=None):
        assert url.endswith(f"/instances/{VALUES['instance_id']}/connection")
        return HttpResponse(200, {"data": {"engine": "smv2", "connected": False, "name": "meu"}}, {})

    result = connections.test_stevo(VALUES, fetch)
    assert result.ok is False and result.facts["WhatsApp conectado"] == "não"
