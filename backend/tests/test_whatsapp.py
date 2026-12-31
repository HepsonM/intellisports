"""Aviso pessoal no WhatsApp (Stevo): o que sai, uma vez só, e o que fica para a próxima volta."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.domain import markets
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
from intellisports.services import connections, host_status, whatsapp
from intellisports.services.http import HttpNetworkError, HttpResponse

KICKOFF = datetime(2026, 12, 26, 15, 0, tzinfo=UTC)
VALUES = {"api_key": "stevo_sk_teste1234", "instance_id": "3f2a1b4c-0000-4000-8000-123456789abc", "to": "5511999999999"}


@pytest.fixture
def world(session_factory, monkeypatch, tmp_path):
    monkeypatch.setattr(whatsapp, "load_values", lambda db, settings, provider: VALUES)
    monkeypatch.setattr(host_status, "STATUS_FILE", tmp_path / "host_status.json")  # nunca o arquivo do notebook
    # Sem `fetch` nos testes, o servidor da instância "não responde": nada sai para a rede de verdade.
    monkeypatch.setattr(whatsapp, "get_json", lambda url, headers=None: HttpResponse(403, {}, {}))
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


SERVER = "https://sm-teste.stevo.chat"


def instance(url, headers=None):
    assert url.endswith(f"/instances/{VALUES['instance_id']}")
    return HttpResponse(200, {"data": {"engine": "SM v2", "server_url": SERVER, "token": "tok-123"}}, {})


def test_live_entry_goes_once_then_the_result_edits_it(world, settings):
    factory, rule_id, match_id = world
    send = Recorder()
    with factory() as db:
        event = _alert(db, rule_id, match_id)
        now = event.at + timedelta(minutes=1)
        assert whatsapp.run(db, settings, now, send=send, sleep=lambda s: None, fetch=instance) == 1
        url, body, headers = send.calls[0]
        # A entrada sai pelo servidor da instância, marcando todos do grupo.
        assert url == f"{SERVER}/send/text" and headers == {"apikey": "tok-123"}
        assert body["number"] == VALUES["to"] and body["mentionAll"] is True
        assert body["text"].startswith("🟢 *ENTRADA AO VIVO* @all")
        assert "Bolton 0 × 0 Burnley" in body["text"] and "⏱️ 55'" in body["text"] and "Odd 2,20" in body["text"]
        assert "não é recomendação" in body["text"]
        entry_id = body["id"]
        assert entry_id.startswith("3EB0") and len(entry_id) == 22
        assert db.get(WhatsappSent, f"alert:{event.id}").message_id == entry_id
        # A mesma entrada não sai de novo; o resultado (gol do Bolton aos 72') edita a mensagem dela (até 14 min).
        assert whatsapp.run(db, settings, now, send=send, sleep=lambda s: None, fetch=instance) == 1
        url, body, headers = send.calls[1]
        assert url == f"{SERVER}/message/edit" and headers == {"apikey": "tok-123"}
        assert body["messageId"] == entry_id and body["chat"] == VALUES["to"]
        assert "ENTRADA AO VIVO" in body["message"] and "Ganhou" in body["message"] and "+1,20 u" in body["message"]
        assert body["message"].endswith("não é recomendação._")
        assert whatsapp.run(db, settings, now, send=send, sleep=lambda s: None, fetch=instance) == 0
        assert len(send.calls) == 2


def test_late_result_replies_quoting_the_entry(world, settings):
    factory, rule_id, match_id = world
    send = Recorder()
    with factory() as db:
        event = _alert(db, rule_id, match_id)
        whatsapp.run(db, settings, event.at + timedelta(minutes=1), send=send, sleep=lambda s: None, fetch=instance)
        entry_id = send.calls[0][1]["id"]
        later = event.at + timedelta(minutes=20)  # passou da janela de edição do WhatsApp
        assert whatsapp.run(db, settings, later, send=send, sleep=lambda s: None, fetch=instance) == 1
        url, body, _ = send.calls[1]
        assert url == f"{SERVER}/send/text" and body["quoted"] == {"messageId": entry_id, "fromMe": True}
        assert body["text"].startswith("✅ *Ganhou* +1,20 u") and "ENTRADA AO VIVO" not in body["text"]
        assert "@all" in body["text"].split("\n")[0] and body["mentionAll"] is True
        assert db.get(WhatsappSent, f"alert_result:{event.id}").detail == "citada"


def test_refused_edit_falls_back_to_quote_and_no_server_to_plain(world, settings):
    factory, rule_id, match_id = world
    with factory() as db:
        event = _alert(db, rule_id, match_id)
        now = event.at + timedelta(minutes=1)
        whatsapp.run(db, settings, now, send=Recorder(), sleep=lambda s: None, fetch=instance)

        class EditRefused(Recorder):
            def __call__(self, url, body, headers=None):
                super().__call__(url, body, headers)
                return HttpResponse(400 if url.endswith("/message/edit") else 200, {}, {})

        send = EditRefused()
        assert whatsapp.run(db, settings, now, send=send, sleep=lambda s: None, fetch=instance) == 1
        assert [c[0].rsplit("/", 2)[-2:] for c in send.calls] == [["message", "edit"], ["send", "text"]]
        assert send.calls[1][1]["text"].startswith("✅ *Ganhou*")

    with factory() as db:  # sem o servidor da instância: sai como mensagem simples, como antes
        db.query(WhatsappSent).filter(WhatsappSent.key.like("alert_result:%")).delete()
        db.commit()
        plain = Recorder()
        assert whatsapp.run(db, settings, now, send=plain, sleep=lambda s: None) == 1
        url, body, headers = plain.calls[0]
        assert url.endswith(f"/instances/{VALUES['instance_id']}/messages") and body["text"].startswith("✅ *Ganhou*")
        assert headers["Authorization"] == f"Bearer {VALUES['api_key']}"
        assert headers["Idempotency-Key"].startswith("intellisports-")


def test_old_entries_are_not_sent_nor_their_results(world, settings):
    factory, rule_id, match_id = world
    send = Recorder()
    with factory() as db:
        event = _alert(db, rule_id, match_id)
        assert whatsapp.run(db, settings, event.at + timedelta(hours=2), send=send, sleep=lambda s: None) == 0
        assert send.calls == []


def test_journal_entries_go_in_one_summary(world, settings, monkeypatch):
    # O texto de cartões e escanteios continua pronto, mesmo sem aviso desde 31/12/2026 (só gols avisam).
    monkeypatch.setattr(markets, "ANNOUNCED_FAMILIES", frozenset({"gols", "cartoes", "escanteios"}))
    factory, _, match_id = world
    send = Recorder()
    decided = KICKOFF - timedelta(minutes=70)
    with factory() as db:
        for market, label, side in (("cards_ah", "Mandante +1", "home"), ("corners_ah", "Visitante 0", "away")):
            db.add(
                PreliveJournalEntry(
                    match_id=match_id,
                    market=market,
                    line=1.0,
                    side=side,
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
        assert whatsapp.run(db, settings, decided + timedelta(seconds=30), send=send, sleep=lambda s: None) == 2
        cards, corners = (c[1]["text"] for c in send.calls)
        assert "ENTRADA PRÉ-JOGO" in cards and "CARTÕES" in cards and "ESCANTEIOS" in corners
        # "Mandante +1": empata ou tem mais (1 atrás devolve); "Visitante 0": tem mais (empate devolve).
        assert "Bolton empata ou tem mais cartões que Burnley" in cards and "Se ficar 1 atrás, devolve." in cards
        assert "Handicap asiático de cartões · Bolton +1" in cards
        assert "Burnley tem mais escanteios que Bolton" in corners and "Se empatar, devolve." in corners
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


@pytest.mark.parametrize(
    ("line", "phrase", "note"),
    [
        (0.0, "A tem mais escanteios que B", "Se empatar, devolve."),
        (-0.5, "A tem mais escanteios que B", None),
        (0.5, "A empata ou tem mais escanteios que B", None),
        (-1.0, "A tem 2 ou mais escanteios a mais que B", "Se tiver exatamente 1 a mais, devolve."),
        (-1.5, "A tem 2 ou mais escanteios a mais que B", None),
        (1.0, "A empata ou tem mais escanteios que B", "Se ficar 1 atrás, devolve."),
        (2.0, "A fica no máximo 1 escanteio atrás de B", "Se ficar exatamente 2 atrás, devolve."),
        (2.5, "A fica no máximo 2 escanteios atrás de B", None),
    ],
)
def test_handicap_phrases(line, phrase, note):
    from intellisports.services.whatsapp_text import handicap_phrase

    assert handicap_phrase("A", "B", line, "escanteios", "escanteio") == (phrase, note)


def test_notebook_battery_and_internet_notices_go_once(world, settings, tmp_path):
    """Monitor do Windows (28/12/2026): saiu da tomada, bateria baixa e internet que caiu viram um aviso cada, uma vez
    só; queda curta (menos de 3 min) e evento antigo (mais de 12 h) não são avisados."""
    import json

    factory, _rule_id, match_id = world
    now = KICKOFF + timedelta(hours=3)
    iso = lambda moment: moment.isoformat()  # noqa: E731
    events = [
        {"kind": "unplugged", "at": iso(now - timedelta(minutes=40)), "percent": 85},
        {"kind": "low", "at": iso(now - timedelta(minutes=10)), "percent": 28},
        {"kind": "offline", "from": iso(KICKOFF - timedelta(hours=1)), "to": iso(now - timedelta(minutes=5))},
        {"kind": "offline", "from": iso(now - timedelta(minutes=4)), "to": iso(now - timedelta(minutes=2))},
        {"kind": "plugged", "at": iso(now - timedelta(hours=13)), "percent": 20},
    ]
    (tmp_path / "host_status.json").write_text(json.dumps({"events": events}), encoding="utf-8-sig")
    send = Recorder()
    with factory() as db:
        db.get(Match, match_id).api_football_id = 101  # jogo acompanhado, rolando durante a queda
        db.commit()
        assert whatsapp.run(db, settings, now, send=send, sleep=lambda s: None) == 3
        texts = [body["text"] for _url, body, _headers in send.calls]
        assert texts[0].startswith("🔋 *Notebook fora da tomada* (bateria em 85%)")
        assert texts[1].startswith("🪫 *Bateria baixa* (bateria em 28%)")
        assert "ficou sem internet* de 26/12 11:00 a 26/12 14:55 (3 h 55 min)" in texts[2]
        assert "Jogos que estavam rolando nesse período: 1" in texts[2]
        assert whatsapp.run(db, settings, now, send=send, sleep=lambda s: None) == 0


def test_corner_and_card_entries_are_not_announced(world, settings):
    factory, _, match_id = world
    send = Recorder()
    decided = KICKOFF - timedelta(minutes=70)
    with factory() as db:
        db.add(
            PreliveJournalEntry(
                match_id=match_id, market="cards_ah", line=1.0, side="home", selection_label="Mandante +1",
                odd=2.0, book="Pinnacle", model=0.6, market_prob=0.55, edge=0.05, kickoff=KICKOFF,
                decided_at=decided, price_at=decided, home_n=10, away_n=10, method="system",
            )
        )  # fmt: skip
        db.commit()
        assert whatsapp.run(db, settings, decided + timedelta(seconds=30), send=send, sleep=lambda s: None) == 0
        assert send.calls == []
