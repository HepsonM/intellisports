"""Claude (Fase 6): orçamento, custo, saída validada, notícias RSS e Professor. Cliente falso: nada chama a API."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import anthropic
import pytest
from cryptography.fernet import Fernet
from pydantic import BaseModel

from intellisports.config import Settings
from intellisports.models import LlmUsage, Match, NewsItem, NewsNote, OddsSnapshot, OddsSnapshotRun, Team, User
from intellisports.services import llm, news, paper_betting, professor

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)

RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Feed</title>
<item><title>Inter perde Lautaro por les\xc3\xa3o</title><link>https://exemplo.com/1</link>
<description><![CDATA[<p>O atacante est&aacute; fora contra o Milan.</p>]]></description>
<pubDate>Fri, 27 Nov 2026 18:00:00 GMT</pubDate></item>
<item><title>Sem data</title><link>https://exemplo.com/2</link></item>
<item><title>Antiga</title><link>https://exemplo.com/3</link><pubDate>Fri, 01 Nov 2024 10:00:00 GMT</pubDate></item>
</channel></rss>"""

ATOM = b"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>A</title>
<entry><title>Milan: Leao volta</title><link href="https://exemplo.com/a"/><updated>2026-11-28T08:00:00Z</updated>
<summary>Liberado pelo departamento m\xc3\xa9dico.</summary></entry></feed>"""


@pytest.fixture
def app_settings():
    return Settings(
        _env_file=None,
        database_url="sqlite://",
        jwt_secret="j" * 40,
        credentials_encryption_key=Fernet.generate_key().decode(),
        anthropic_api_key="sk-ant-" + "x" * 40,
    )


class FakeClient:
    """Imita `client.beta.messages.create` e guarda os pedidos."""

    def __init__(self, payload, stop_reason="end_turn", model="claude-opus-5-5", usage=(1000, 500, 0, 0)):
        self.payload, self.stop_reason, self.model, self.usage = payload, stop_reason, model, usage
        self.requests: list[dict] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **request):
        self.requests.append(request)
        if isinstance(self.payload, Exception):
            raise self.payload
        text = self.payload if isinstance(self.payload, str) else json.dumps(self.payload)
        i, o, w, r = self.usage
        return SimpleNamespace(
            model=self.model,
            stop_reason=self.stop_reason,
            content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
            usage=SimpleNamespace(
                input_tokens=i, output_tokens=o, cache_creation_input_tokens=w, cache_read_input_tokens=r
            ),
        )


class Answer(BaseModel):
    answer: str


@pytest.fixture
def user_id(session_factory):
    with session_factory() as db:
        user = User(email="d@exemplo.com", password_hash="x", adult_confirmed_at=NOW)
        db.add(user)
        db.commit()
        return user.id


def ask(db, app_settings, user_id, client, model="claude-opus-5-5", now=NOW, max_tokens=8000):
    return llm.ask_json(
        db,
        app_settings,
        user_id,
        "professor",
        model,
        "sistema",
        "pergunta",
        Answer,
        now,
        max_tokens=max_tokens,
        client_factory=lambda _key: client,
    )


# --- Orçamento e custo ---------------------------------------------------------------------------------------------


def test_cost_uses_the_price_table_including_cache():
    usage = SimpleNamespace(
        input_tokens=1_000_000, output_tokens=100_000, cache_creation_input_tokens=200_000, cache_read_input_tokens=0
    )
    # Opus 5.5: 1M × US$ 4 + 0,1M × US$ 20 + 0,2M × US$ 5 (gravar cache = 1,25 × entrada) = US$ 7,00.
    assert llm.cost_usd("claude-opus-5-5", usage) == pytest.approx(7.0)
    read = SimpleNamespace(input_tokens=0, output_tokens=0, cache_creation_input_tokens=0, cache_read_input_tokens=1e6)
    assert llm.cost_usd("claude-haiku-5-5", read) == pytest.approx(0.01)


def test_call_records_usage_and_validates_json(session_factory, app_settings, user_id):
    client = FakeClient({"answer": "ok"})
    with session_factory() as db:
        result = ask(db, app_settings, user_id, client)
        assert result.data.answer == "ok"
        # 1.000 × US$ 4/M + 500 × US$ 20/M = US$ 0,014.
        assert result.cost_usd == pytest.approx(0.014)
        row = db.query(LlmUsage).one()
        assert row.ok and row.purpose == "professor" and row.cost_usd == pytest.approx(0.014)
    request = client.requests[0]
    assert request["output_config"]["format"]["schema"]["additionalProperties"] is False
    assert request["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert request["fallbacks"] == "default" and request["betas"] == ["server-side-fallback-2026-07-01"]


def test_haiku_has_no_server_fallback(session_factory, app_settings, user_id):
    client = FakeClient({"answer": "ok"}, model="claude-haiku-5-5")
    with session_factory() as db:
        ask(db, app_settings, user_id, client, model="claude-haiku-5-5")
    assert "fallbacks" not in client.requests[0]


def test_budget_blocks_before_calling_the_api(session_factory, app_settings, user_id):
    client = FakeClient({"answer": "ok"})
    with session_factory() as db:
        settings = llm.get_settings(db, user_id)
        settings.monthly_budget_usd = 0.10
        db.add(
            LlmUsage(
                user_id=user_id, at=NOW - timedelta(days=1), purpose="news", model="claude-opus-5-5", cost_usd=0.05
            )
        )
        db.commit()
        # Pior caso: 8.000 tokens de saída × US$ 20/M = US$ 0,16 > US$ 0,05 restantes.
        with pytest.raises(llm.LlmError) as error:
            ask(db, app_settings, user_id, client)
        assert error.value.code == "budget" and client.requests == []
        # Gasto do mês passado não conta.
        assert llm.month_spent(db, user_id, NOW + timedelta(days=5)) == 0.0


@pytest.mark.parametrize(
    ("payload", "stop", "code"),
    [
        ({"answer": "x"}, "refusal", "refusal"),
        ({"answer": "x"}, "max_tokens", "truncated"),
        ("não é json", "end_turn", "invalid_output"),
        ({"outra": 1}, "end_turn", "invalid_output"),
    ],
)
def test_bad_outputs_are_recorded_and_refused(session_factory, app_settings, user_id, payload, stop, code):
    with session_factory() as db:
        with pytest.raises(llm.LlmError) as error:
            ask(db, app_settings, user_id, FakeClient(payload, stop_reason=stop))
        assert error.value.code == code
        row = db.query(LlmUsage).one()
        assert not row.ok and row.error_code == code and row.cost_usd > 0  # tokens gastos contam no orçamento


def test_api_errors_never_leak_text(session_factory, app_settings, user_id):
    # Instância sem passar pelo construtor do SDK (que exige uma resposta HTTP): basta o tipo para a classificação.
    exc = anthropic.AuthenticationError.__new__(anthropic.AuthenticationError)
    Exception.__init__(exc, "segredo sk-ant-vazado")
    with session_factory() as db:
        with pytest.raises(llm.LlmError) as error:
            ask(db, app_settings, user_id, FakeClient(exc))
        assert error.value.code == "anthropic_invalid_key" and "sk-ant" not in error.value.message
        assert db.query(LlmUsage).one().cost_usd == 0


def test_missing_key(session_factory, user_id):
    bare = Settings(
        _env_file=None,
        database_url="sqlite://",
        jwt_secret="j" * 40,
        credentials_encryption_key=Fernet.generate_key().decode(),
    )
    with session_factory() as db, pytest.raises(llm.LlmError) as error:
        ask(db, bare, user_id, FakeClient({"answer": "ok"}))
    assert error.value.code == "not_configured"


# --- Notícias ------------------------------------------------------------------------------------------------------


def test_parse_rss_and_atom_keeps_only_title_link_date_summary():
    items = news.parse_feed(RSS)
    assert [i.title for i in items] == ["Inter perde Lautaro por lesão", "Antiga"]
    assert items[0].summary == "O atacante está fora contra o Milan."
    assert items[0].published_at == datetime(2026, 11, 27, 18, 0, tzinfo=UTC)
    (atom,) = news.parse_feed(ATOM)
    assert atom.link == "https://exemplo.com/a" and atom.summary == "Liberado pelo departamento médico."
    with pytest.raises(news.NewsError):
        news.parse_feed(b"<html>nada")


@pytest.fixture
def serie_a(session_factory, user_id):
    with session_factory() as db:
        inter, milan, roma = (Team(country="Italy", name=n) for n in ("Inter", "Milan", "Roma"))
        db.add_all([inter, milan, roma])
        db.flush()
        match = Match(
            league="SERIE_A",
            season="2026/27",
            kickoff_utc=NOW + timedelta(days=1),
            home_team_id=inter.id,
            away_team_id=milan.id,
            status="scheduled",
            source="football_data_org",
        )
        db.add(match)
        db.commit()
        return {"inter": inter.id, "milan": milan.id, "roma": roma.id, "match": match.id}


TEST_FEED = news.Feed("teste", "Feed de teste", "SERIE_A", "https://exemplo.com/rss", "it")


@pytest.fixture(autouse=True)
def test_feed(monkeypatch):
    """Os feeds reais só entram com decisão do usuário; os testes usam um feed fictício."""
    monkeypatch.setattr(news, "FEEDS", (TEST_FEED,))


def gazzetta(feed_bytes):
    def download(url):
        assert url == TEST_FEED.url
        return feed_bytes

    return download


def test_fetch_respects_interval_and_skips_old_items(session_factory, serie_a):
    with session_factory() as db:
        assert news.refresh_league(db, "SERIE_A", NOW, gazzetta(RSS)) == 1  # a de 2024 fica de fora
        assert news.refresh_league(db, "SERIE_A", NOW + timedelta(minutes=10), gazzetta(ATOM)) == 0  # cedo demais
        assert news.refresh_league(db, "SERIE_A", NOW + timedelta(minutes=31), gazzetta(ATOM)) == 1
        assert db.query(NewsItem).count() == 2


def test_analysis_links_notes_to_upcoming_match_and_drops_unknown_teams(
    session_factory, app_settings, user_id, serie_a
):
    with session_factory() as db:
        news.refresh_league(db, "SERIE_A", NOW, gazzetta(RSS))
        payload = {
            "notes": [
                {
                    "item": 0,
                    "team_id": serie_a["inter"],
                    "kind": "injury",
                    "status": "out",
                    "player": "Lautaro",
                    "summary_pt": "Lautaro está fora por lesão.",
                },
                {
                    "item": 0,
                    "team_id": 999,
                    "kind": "other",
                    "status": "unknown",
                    "player": None,
                    "summary_pt": "Fato de time fora da lista.",
                },
                {
                    "item": 7,
                    "team_id": serie_a["inter"],
                    "kind": "injury",
                    "status": "out",
                    "player": "X",
                    "summary_pt": "Item inexistente.",
                },
            ]
        }
        client = FakeClient(payload)
        summary = news.analyze_league(db, app_settings, user_id, "SERIE_A", NOW, client_factory=lambda _k: client)
        assert (summary.items, summary.notes) == (1, 2)
        notes = {n.summary: n for n in db.query(NewsNote)}
        assert notes["Lautaro está fora por lesão."].match_id == serie_a["match"]
        assert notes["Fato de time fora da lista."].team_id is None
        # Só os times dos jogos dos próximos dias vão para o Claude, e a notícia vai como dado delimitado.
        content = client.requests[0]["messages"][0]["content"]
        assert "Inter" in content and "Roma" not in content and "<noticias>" in content
        with pytest.raises(news.NewsError) as error:
            news.analyze_league(db, app_settings, user_id, "SERIE_A", NOW, client_factory=lambda _k: client)
        assert error.value.code == "nothing_new"


# --- Professor -----------------------------------------------------------------------------------------------------


@pytest.fixture
def placed_bet(session_factory, user_id, serie_a):
    with session_factory() as db:
        run = OddsSnapshotRun(
            captured_at=NOW - timedelta(minutes=5), league="SERIE_A", events=1, linked=1, unmatched=[]
        )
        db.add(run)
        db.flush()
        for selection, price in {"home": 2.0, "draw": 3.4, "away": 3.9}.items():
            db.add(
                OddsSnapshot(
                    run_id=run.id,
                    captured_at=run.captured_at,
                    match_id=serie_a["match"],
                    bookmaker="market_avg",
                    market="1x2",
                    line=0.0,
                    selection=selection,
                    price=price,
                    books=8,
                )
            )
        db.commit()
        bet = paper_betting.place(
            db, db.get(User, user_id), paper_betting.BetRequest(serie_a["match"], "1x2", 0.0, "home"), NOW, "paper"
        )
        return bet.id


def test_professor_gets_computed_facts_and_text_is_reused(session_factory, app_settings, user_id, placed_bet):
    client = FakeClient({"title": "Sua aposta", "text": "A odd 2,00 implica 50%."})
    factory = lambda _k: client  # noqa: E731
    with session_factory() as db:
        note = professor.explain_bet(db, app_settings, user_id, placed_bet, NOW, client_factory=factory)
        assert note.text.startswith("Sua aposta") and note.cost_usd > 0
        content = client.requests[0]["messages"][0]["content"]
        assert '"probabilidade_implicita": "50.0%"' in content and "Inter × Milan" in content
        assert "ainda sem odd de fechamento" in content
        again = professor.explain_bet(db, app_settings, user_id, placed_bet, NOW, client_factory=factory)
        assert again.id == note.id and len(client.requests) == 1  # guardado: não gasta de novo

        match = db.get(Match, db.get(paper_betting.PaperBet, placed_bet).match_id)
        match.status, match.home_goals, match.away_goals = "finished", 2, 1
        db.commit()
        paper_betting.settle(db, user_id, NOW + timedelta(days=1, hours=3))
        settled = professor.explain_bet(db, app_settings, user_id, placed_bet, NOW, client_factory=factory)
        assert settled.id != note.id and '"resultado": "ganhou"' in client.requests[1]["messages"][0]["content"]


def test_weekly_summary_facts(session_factory, app_settings, user_id):
    client = FakeClient({"title": "Semana", "text": "Nenhuma aposta."})
    with session_factory() as db:
        note = professor.weekly_summary(db, app_settings, user_id, NOW, client_factory=lambda _k: client)
        assert note.ref == "2026-W48:0"
        content = client.requests[0]["messages"][0]["content"]
        assert '"apostas_liquidadas_na_semana": 0' in content and "nenhum" in content


def test_unknown_bet(session_factory, app_settings, user_id):
    with session_factory() as db, pytest.raises(professor.ProfessorError):
        professor.explain_bet(db, app_settings, user_id, uuid.uuid4(), NOW, client_factory=lambda _k: None)


# --- API -----------------------------------------------------------------------------------------------------------


def test_api_usage_settings_and_news(client, auth_headers):
    body = client.get("/api/llm/usage", headers=auth_headers).json()
    assert body["monthly_budget_usd"] == 10.0 and body["spent_usd"] == 0 and body["news_model"] == "claude-opus-5-5"
    updated = client.put(
        "/api/llm/settings",
        json={"monthly_budget_usd": 5, "news_model": "claude-haiku-5-5", "professor_model": "claude-opus-5-5"},
        headers=auth_headers,
    ).json()
    assert updated["monthly_budget_usd"] == 5 and updated["news_model"] == "claude-haiku-5-5"
    bad = client.put(
        "/api/llm/settings",
        json={"monthly_budget_usd": 5, "news_model": "gpt", "professor_model": "claude-opus-5-5"},
        headers=auth_headers,
    )
    assert bad.status_code == 422
    view = client.get("/api/news?league=SERIE_A", headers=auth_headers).json()
    assert view["feeds"][0]["name"] == "Feed de teste" and view["matches"] == []
    analyze = client.post("/api/news/analyze", json={"league": "SERIE_A"}, headers=auth_headers)
    assert analyze.status_code == 409 and analyze.json()["detail"]["code"] == "nothing_new"


def test_manual_note_goes_through_the_same_analysis(session_factory, app_settings, user_id, serie_a):
    with session_factory() as db:
        with pytest.raises(news.NewsError):
            news.add_manual(db, "SERIE_A", "curto", NOW)
        with pytest.raises(news.NewsError):
            news.add_manual(db, "SERIE_A", "x" * (news.MAX_MANUAL_CHARS + 1), NOW)
        item = news.add_manual(
            db, "SERIE_A", "Milan sem Leão contra a Inter.\nLesão muscular, volta em 2 semanas.", NOW
        )
        assert item.source == "manual" and item.title == "Milan sem Leão contra a Inter."
        payload = {
            "notes": [
                {
                    "item": 0,
                    "team_id": serie_a["milan"],
                    "kind": "injury",
                    "status": "out",
                    "player": "Leão",
                    "summary_pt": "Leão está fora por lesão muscular.",
                }
            ]
        }
        client = FakeClient(payload)
        summary = news.analyze_league(db, app_settings, user_id, "SERIE_A", NOW, client_factory=lambda _k: client)
        assert summary.notes == 1 and db.query(NewsNote).one().match_id == serie_a["match"]
        assert "volta em 2 semanas" in client.requests[0]["messages"][0]["content"]


def test_api_manual_note(client, auth_headers):
    ok = client.post(
        "/api/news/manual",
        json={"league": "EPL", "text": "Arsenal confirma Saka fora do clássico."},
        headers=auth_headers,
    )
    assert ok.status_code == 201
    view = client.get("/api/news?league=EPL", headers=auth_headers).json()
    assert view["pending_items"] == 1 and view["items"][0]["source"] == "Sua nota"
    short = client.post("/api/news/manual", json={"league": "EPL", "text": "oi"}, headers=auth_headers)
    assert short.status_code == 422 and short.json()["detail"]["code"] == "too_short"


# --- Pesquisa na web e contexto estatístico ------------------------------------------------------------------------


class SequenceClient:
    """Devolve respostas em sequência (para testar a continuação depois de `pause_turn`)."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.requests: list[dict] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **request):
        self.requests.append(request)
        return self.responses.pop(0)


def research_response(stop_reason, content, searches, usage=(2000, 400)):
    return SimpleNamespace(
        model="claude-opus-5-5",
        stop_reason=stop_reason,
        content=content,
        usage=SimpleNamespace(
            input_tokens=usage[0],
            output_tokens=usage[1],
            cache_creation_input_tokens=0,
            cache_read_input_tokens=0,
            server_tool_use=SimpleNamespace(web_search_requests=searches),
        ),
    )


REPORT = {
    "notes": [
        {
            "team": "away",
            "kind": "injury",
            "status": "out",
            "player": "Leão",
            "summary_pt": "Leão está fora.",
            "source_url": "https://exemplo.com/milan",
            "source_title": "Notícia do Milan",
        },
        {
            "team": "home",
            "kind": "lineup",
            "status": "unknown",
            "player": None,
            "summary_pt": "Provável escalação da Inter com Lautaro.",
            "source_url": "https://exemplo.com/inter",
            "source_title": "Inter",
        },
    ]
}


def test_research_continues_after_pause_and_counts_search_cost(session_factory, app_settings, user_id, serie_a):
    paused = research_response("pause_turn", [SimpleNamespace(type="server_tool_use", name="web_search")], 2)
    done = research_response(
        "tool_use", [SimpleNamespace(type="tool_use", name="registrar_fatos", input=REPORT)], 1, usage=(3000, 600)
    )
    client = SequenceClient([paused, done])
    with session_factory() as db:
        summary = news.research_match(
            db, app_settings, user_id, serie_a["match"], NOW, client_factory=lambda _k: client
        )
        assert summary.notes == 2
        # Tokens: (5.000 × 4 + 1.000 × 20) / 1M = US$ 0,04; 3 buscas × US$ 0,01 = US$ 0,03.
        assert summary.cost_usd == pytest.approx(0.07)
        usage = db.query(LlmUsage).one()
        assert usage.web_searches == 3 and usage.purpose == "research" and usage.ok
        notes = {n.summary: n for n in db.query(NewsNote)}
        assert notes["Leão está fora."].team_id == serie_a["milan"]
        assert notes["Leão está fora."].match_id == serie_a["match"]
    first, second = client.requests
    tools = {t.get("type", "custom"): t for t in first["tools"]}
    assert tools["web_search_20250305"]["max_uses"] == 4 and first["tool_choice"] == {"type": "auto"}
    # A continuação reenvia a resposta parcial, sem mensagem nova do usuário.
    assert [m["role"] for m in second["messages"]] == ["user", "assistant"]


def test_research_without_report_is_invalid(session_factory, app_settings, user_id, serie_a):
    client = SequenceClient([research_response("end_turn", [SimpleNamespace(type="text", text="Achei isto.")], 1)])
    with session_factory() as db:
        with pytest.raises(llm.LlmError) as error:
            news.research_match(db, app_settings, user_id, serie_a["match"], NOW, client_factory=lambda _k: client)
        assert error.value.code == "invalid_output"
        assert db.query(LlmUsage).one().cost_usd > 0 and db.query(NewsNote).count() == 0


def test_research_budget_counts_searches(session_factory, app_settings, user_id, serie_a):
    with session_factory() as db:
        llm.get_settings(db, user_id).monthly_budget_usd = 0.30
        db.commit()
        client = SequenceClient([])
        with pytest.raises(llm.LlmError) as error:
            news.research_match(db, app_settings, user_id, serie_a["match"], NOW, client_factory=lambda _k: client)
        assert error.value.code == "budget" and client.requests == []


def test_research_only_upcoming(session_factory, app_settings, user_id, serie_a):
    with session_factory() as db:
        db.get(Match, serie_a["match"]).status = "finished"
        db.commit()
        with pytest.raises(news.NewsError) as error:
            news.research_match(db, app_settings, user_id, serie_a["match"], NOW, client_factory=lambda _k: None)
        assert error.value.code == "not_upcoming"


def test_match_context_uses_only_past_games(session_factory, serie_a):
    from intellisports.services import match_context

    with session_factory() as db:
        past = [
            (serie_a["inter"], serie_a["milan"], 2, 1, 2, 3),
            (serie_a["milan"], serie_a["inter"], 0, 0, 1, 1),
            (serie_a["inter"], serie_a["roma"], 3, 1, None, None),
        ]
        for days, (home, away, hg, ag, hy, ay) in enumerate(past, start=10):
            db.add(
                Match(
                    league="SERIE_A",
                    season="2025/26",
                    kickoff_utc=NOW - timedelta(days=days),
                    home_team_id=home,
                    away_team_id=away,
                    status="finished",
                    home_goals=hg,
                    away_goals=ag,
                    home_yellow=hy,
                    away_yellow=ay,
                    home_red=0,
                    away_red=0,
                    source="x",
                )
            )
        # Jogo depois do apito: nunca pode aparecer no contexto.
        db.add(
            Match(
                league="SERIE_A",
                season="2026/27",
                kickoff_utc=NOW + timedelta(days=3),
                home_team_id=serie_a["milan"],
                away_team_id=serie_a["inter"],
                status="finished",
                home_goals=5,
                away_goals=0,
                source="x",
            )
        )
        db.commit()
        ctx = match_context.build(db, serie_a["match"])
        h2h = ctx.head_to_head
        assert (h2h.home_wins, h2h.draws, h2h.away_wins) == (1, 1, 0) and len(h2h.games) == 2
        assert h2h.average_goals == pytest.approx(1.5) and h2h.over_2_5 == pytest.approx(0.5)
        assert ctx.home.results == "VEV" and ctx.home.goals_for == pytest.approx(5 / 3)
        assert ctx.home.card_games == 2 and ctx.home.yellow == pytest.approx(1.5)
        assert any("amostra pequena" in n for n in ctx.notes)


def test_api_context_and_research_errors(client, auth_headers):
    assert client.get("/api/matches/999/context", headers=auth_headers).status_code == 404
    response = client.post("/api/news/research", json={"match_id": 999}, headers=auth_headers)
    assert response.status_code == 409 and response.json()["detail"]["code"] == "not_found"
