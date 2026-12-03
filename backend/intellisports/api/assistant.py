"""Claude: orçamento e custos, Notícias e Escalações, Professor (Fase 6)."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import aliased

from intellisports.api.deps import DbDep, SettingsDep, UserDep, fail
from intellisports.models import LlmUsage, Match, NewsFeedFetch, NewsItem, NewsNote, ProfessorNote, Team, as_utc
from intellisports.services import llm, match_context, news, professor
from intellisports.services.leagues import LEAGUES

router = APIRouter(prefix="/api", tags=["assistant"])


def _now() -> datetime:
    return datetime.now(UTC)


def _llm_fail(error: llm.LlmError) -> None:
    code = {
        "budget": status.HTTP_402_PAYMENT_REQUIRED,
        "not_configured": status.HTTP_409_CONFLICT,
        "invalid_model": status.HTTP_422_UNPROCESSABLE_CONTENT,
    }.get(error.code, status.HTTP_502_BAD_GATEWAY)
    fail(code, error.code, error.message)


# --- Orçamento e custos ---------------------------------------------------------------------------------------------


class ModelOption(BaseModel):
    id: str
    label: str
    input: float
    output: float


class UsageRow(BaseModel):
    at: datetime
    purpose: str
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    web_searches: int
    cost_usd: float
    ok: bool
    error_code: str | None


class UsageView(BaseModel):
    monthly_budget_usd: float
    spent_usd: float
    remaining_usd: float
    month_start: datetime
    news_model: str
    professor_model: str
    by_purpose: dict[str, float]
    calls: int
    recent: list[UsageRow]
    models: list[ModelOption]
    max_budget_usd: float = llm.MAX_BUDGET_USD
    web_search_usd: float = llm.WEB_SEARCH_USD


class SettingsBody(BaseModel):
    monthly_budget_usd: float = Field(gt=0, le=llm.MAX_BUDGET_USD)
    news_model: str
    professor_model: str


def _usage_view(db: Any, user_id: uuid.UUID) -> UsageView:
    now = _now()
    settings = llm.get_settings(db, user_id)
    start = llm.month_start(now)
    rows = list(
        db.scalars(
            select(LlmUsage).where(LlmUsage.user_id == user_id, LlmUsage.at >= start).order_by(LlmUsage.at.desc())
        )
    )
    spent = sum(r.cost_usd for r in rows)
    by_purpose: dict[str, float] = {}
    for r in rows:
        by_purpose[r.purpose] = by_purpose.get(r.purpose, 0.0) + r.cost_usd
    return UsageView(
        monthly_budget_usd=settings.monthly_budget_usd,
        spent_usd=round(spent, 4),
        remaining_usd=round(max(0.0, settings.monthly_budget_usd - spent), 4),
        month_start=start,
        news_model=settings.news_model,
        professor_model=settings.professor_model,
        by_purpose={k: round(v, 4) for k, v in by_purpose.items()},
        calls=len(rows),
        recent=[
            UsageRow(
                at=as_utc(r.at),
                purpose=r.purpose,
                model=r.model,
                input_tokens=r.input_tokens + r.cache_creation_tokens,
                output_tokens=r.output_tokens,
                cache_read_tokens=r.cache_read_tokens,
                web_searches=r.web_searches or 0,
                cost_usd=round(r.cost_usd, 5),
                ok=r.ok,
                error_code=r.error_code,
            )
            for r in rows[:20]
        ],
        models=[ModelOption(id=k, label=p.label, input=p.input, output=p.output) for k, p in llm.PRICES.items()],
    )


@router.get("/llm/usage")
def usage(user: UserDep, db: DbDep) -> UsageView:
    return _usage_view(db, user.id)


@router.put("/llm/settings")
def update_settings(body: SettingsBody, user: UserDep, db: DbDep) -> UsageView:
    if body.news_model not in llm.PRICES or body.professor_model not in llm.PRICES:
        fail(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_model", "Modelo do Claude não suportado.")
    settings = llm.get_settings(db, user.id)
    settings.monthly_budget_usd = round(body.monthly_budget_usd, 2)
    settings.news_model, settings.professor_model = body.news_model, body.professor_model
    db.commit()
    return _usage_view(db, user.id)


# --- Notícias e Escalações ------------------------------------------------------------------------------------------


class FeedView(BaseModel):
    id: str
    name: str
    league: str
    last_fetched_at: datetime | None
    status: str | None
    items: int | None


class NoteView(BaseModel):
    id: int
    team: str | None
    kind: str
    status: str
    player: str | None
    summary: str
    created_at: datetime
    source: str
    link: str
    title: str
    published_at: datetime


class MatchNotes(BaseModel):
    match_id: int
    kickoff_utc: datetime
    home: str
    away: str
    notes: list[NoteView]


class ItemView(BaseModel):
    source: str
    title: str
    link: str
    published_at: datetime
    analyzed: bool


class NewsView(BaseModel):
    league: str
    feeds: list[FeedView]
    pending_items: int
    matches: list[MatchNotes]
    other_notes: list[NoteView]
    items: list[ItemView]


class LeagueBody(BaseModel):
    league: str


class AnalyzeView(BaseModel):
    items: int
    notes: int
    cost_usd: float
    model: str


def _check_league(league: str) -> None:
    if league not in LEAGUES:
        fail(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_league", "Liga inválida.")


@router.get("/news")
def list_news(user: UserDep, db: DbDep, league: str = Query()) -> NewsView:
    _check_league(league)
    now = _now()
    feeds = []
    for feed in news.FEEDS:
        if feed.league != league:
            continue
        fetch = db.get(NewsFeedFetch, feed.id)
        feeds.append(
            FeedView(
                id=feed.id,
                name=feed.name,
                league=feed.league,
                last_fetched_at=as_utc(fetch.fetched_at) if fetch else None,
                status=fetch.status if fetch else None,
                items=fetch.items if fetch else None,
            )
        )
    since = now - news.LOOKBACK
    items = list(
        db.scalars(
            select(NewsItem)
            .where(NewsItem.league == league, NewsItem.published_at >= since)
            .order_by(NewsItem.published_at.desc())
        )
    )
    team = aliased(Team)
    rows = db.execute(
        select(NewsNote, NewsItem, team.name)
        .join(NewsItem, NewsItem.id == NewsNote.item_id)
        .outerjoin(team, team.id == NewsNote.team_id)
        .where(NewsNote.user_id == user.id, NewsNote.league == league, NewsNote.created_at >= now - timedelta(days=7))
        .order_by(NewsNote.created_at.desc())
    ).all()
    sources = {f.id: f.name for f in news.FEEDS} | {news.MANUAL_SOURCE: "Sua nota", news.WEB_SOURCE: "Busca do Claude"}

    def view(note: NewsNote, item: NewsItem, team_name: str | None) -> NoteView:
        return NoteView(
            id=note.id,
            team=team_name,
            kind=note.kind,
            status=note.status,
            player=note.player,
            summary=note.summary,
            created_at=as_utc(note.created_at),
            source=sources.get(item.source, item.source),
            link=item.link,
            title=item.title,
            published_at=as_utc(item.published_at),
        )

    home, away = aliased(Team), aliased(Team)
    upcoming = db.execute(
        select(Match, home.name, away.name)
        .join(home, home.id == Match.home_team_id)
        .join(away, away.id == Match.away_team_id)
        .where(
            Match.league == league,
            Match.status.in_(("scheduled", "live")),
            Match.kickoff_utc >= now - timedelta(hours=3),
            Match.kickoff_utc <= now + news.HORIZON,
        )
        .order_by(Match.kickoff_utc)
    ).all()
    by_match: dict[int, list[NoteView]] = {}
    other: list[NoteView] = []
    for note, item, team_name in rows:
        target = by_match.setdefault(note.match_id, []) if note.match_id else other
        target.append(view(note, item, team_name))
    return NewsView(
        league=league,
        feeds=feeds,
        pending_items=sum(1 for i in items if i.analyzed_at is None),
        matches=[
            MatchNotes(match_id=m.id, kickoff_utc=as_utc(m.kickoff_utc), home=h, away=a, notes=by_match.get(m.id, []))
            for m, h, a in upcoming
        ],
        other_notes=other[:30],
        items=[
            ItemView(
                source=sources.get(i.source, i.source),
                title=i.title,
                link=i.link,
                published_at=as_utc(i.published_at),
                analyzed=i.analyzed_at is not None,
            )
            for i in items[:60]
        ],
    )


@router.post("/news/refresh")
def refresh_news(body: LeagueBody, user: UserDep, db: DbDep) -> dict[str, int]:
    """Lê os feeds RSS da liga (não usa o Claude, não custa nada)."""
    _check_league(body.league)
    return {"new_items": news.refresh_league(db, body.league, _now())}


class ManualBody(BaseModel):
    league: str
    text: str = Field(max_length=news.MAX_MANUAL_CHARS + 100)


@router.post("/news/manual", status_code=status.HTTP_201_CREATED)
def add_manual(body: ManualBody, user: UserDep, db: DbDep) -> dict[str, int]:
    """Nota do usuário (o que ele leu). Não chama o Claude; a análise é um clique separado."""
    try:
        item = news.add_manual(db, body.league, body.text, _now())
    except news.NewsError as error:
        fail(status.HTTP_422_UNPROCESSABLE_CONTENT, error.code, error.message)
    return {"id": item.id}


@router.post("/news/analyze")
def analyze_news(body: LeagueBody, user: UserDep, db: DbDep, settings: SettingsDep) -> AnalyzeView:
    _check_league(body.league)
    try:
        result = news.analyze_league(db, settings, user.id, body.league, _now())
    except news.NewsError as error:
        fail(status.HTTP_409_CONFLICT, error.code, error.message)
    except llm.LlmError as error:
        _llm_fail(error)
    return AnalyzeView(items=result.items, notes=result.notes, cost_usd=result.cost_usd, model=result.model)


class ResearchBody(BaseModel):
    match_id: int


class ResearchView(BaseModel):
    notes: int
    cost_usd: float
    model: str


@router.post("/news/research")
def research_match(body: ResearchBody, user: UserDep, db: DbDep, settings: SettingsDep) -> ResearchView:
    """O Claude pesquisa o jogo na web (busca da Anthropic, como no chat) e registra os fatos com a fonte."""
    try:
        result = news.research_match(db, settings, user.id, body.match_id, _now())
    except news.NewsError as error:
        fail(status.HTTP_409_CONFLICT, error.code, error.message)
    except llm.LlmError as error:
        _llm_fail(error)
    return ResearchView(notes=result.notes, cost_usd=result.cost_usd, model=result.model)


@router.get("/matches/{match_id}/context")
def context(match_id: int, user: UserDep, db: DbDep) -> match_context.MatchContext:
    """Confronto direto, forma, cartões e escanteios, calculados pelo nosso histórico (sem o Claude, sem custo)."""
    result = match_context.build(db, match_id)
    if result is None:
        fail(status.HTTP_404_NOT_FOUND, "not_found", "Jogo não encontrado.")
    return result


# --- Professor ------------------------------------------------------------------------------------------------------


class ProfessorView(BaseModel):
    id: int
    kind: str
    ref: str
    created_at: datetime
    model: str
    text: str
    cost_usd: float


def _professor_view(note: ProfessorNote) -> ProfessorView:
    return ProfessorView(
        id=note.id,
        kind=note.kind,
        ref=note.ref,
        created_at=as_utc(note.created_at),
        model=note.model,
        text=note.text,
        cost_usd=round(note.cost_usd, 5),
    )


@router.post("/professor/bets/{bet_id}")
def explain_bet(bet_id: uuid.UUID, user: UserDep, db: DbDep, settings: SettingsDep) -> ProfessorView:
    try:
        note = professor.explain_bet(db, settings, user.id, bet_id, _now())
    except professor.ProfessorError as error:
        fail(status.HTTP_404_NOT_FOUND, error.code, error.message)
    except llm.LlmError as error:
        _llm_fail(error)
    return _professor_view(note)


@router.post("/professor/weekly")
def weekly(user: UserDep, db: DbDep, settings: SettingsDep) -> ProfessorView:
    try:
        note = professor.weekly_summary(db, settings, user.id, _now())
    except llm.LlmError as error:
        _llm_fail(error)
    return _professor_view(note)


@router.get("/professor/notes")
def professor_notes(user: UserDep, db: DbDep, kind: str | None = None) -> list[ProfessorView]:
    query = select(ProfessorNote).where(ProfessorNote.user_id == user.id)
    if kind:
        query = query.where(ProfessorNote.kind == kind)
    return [_professor_view(n) for n in db.scalars(query.order_by(ProfessorNote.created_at.desc()).limit(30))]


# --- Notícias: a rodada e um jogo (03/12/2026) ---------------------------------------------------------------------


@router.get("/news/board")
def news_board(db: DbDep, user: UserDep) -> dict[str, Any]:
    """Jogos dos próximos 7 dias com desfalques (API-Football), escalação e notas, para a tela Notícias."""
    from intellisports.services import injuries

    return injuries.board(db, user.id, datetime.now(UTC))


@router.get("/news/matches/{match_id}")
def news_match(match_id: int, db: DbDep, user: UserDep) -> dict[str, Any]:
    """Quem joga num jogo: desfalques, titular habitual fora (com a escalação) e as notas, por time."""
    from intellisports.services import injuries

    match = db.get(Match, match_id)
    if match is None:
        fail(status.HTTP_404_NOT_FOUND, "not_found", "Jogo não encontrado.")
    return injuries.match_view(db, user.id, match)


class MatchNoteBody(BaseModel):
    text: str = Field(min_length=3, max_length=500)
    side: str | None = None  # home | away | None (o jogo todo)


@router.post("/news/matches/{match_id}/notes", status_code=status.HTTP_201_CREATED)
def add_match_note(match_id: int, body: MatchNoteBody, user: UserDep, db: DbDep) -> dict[str, int]:
    """Nota do usuário num jogo (o que ele leu), sem o Claude e sem custo. Contexto, nunca entrada de modelo."""
    match = db.get(Match, match_id)
    if match is None:
        fail(status.HTTP_404_NOT_FOUND, "not_found", "Jogo não encontrado.")
    now = _now()
    item = NewsItem(source="manual", league=match.league, link=f"manual:{uuid.uuid4()}",
                    title=news.clean_text(body.text, 400) or "nota", summary="", published_at=now, fetched_at=now,
                    analyzed_at=now)  # fmt: skip
    db.add(item)
    db.flush()
    team_id = match.home_team_id if body.side == "home" else match.away_team_id if body.side == "away" else None
    note = NewsNote(user_id=user.id, league=match.league, item_id=item.id, team_id=team_id, match_id=match.id,
                    kind="other", status="unknown", player=None, summary=news.clean_text(body.text, 500),
                    created_at=now, model="manual")  # fmt: skip
    db.add(note)
    db.commit()
    return {"id": note.id}
