"""Ao vivo (Fase 7): acompanhar um jogo, ver pressão, probabilidades, estatísticas, eventos e alertas."""

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, status
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import aliased

from intellisports.api.deps import DbDep, UserDep, fail
from intellisports.models import (
    AlertEvent,
    AlertRule,
    LiveOdds,
    LivePlayer,
    LiveSnapshot,
    LiveTrack,
    Match,
    Team,
    as_utc,
)
from intellisports.services import (
    alerts,
    api_football,
    journal,
    live,
    live_insights,
    live_model,
    odds_math,
    prelive,
    prelive_backtest,
    pressure,
    sportmonks,
)
from intellisports.services import replay as replay_service

router = APIRouter(prefix="/api/live", tags=["live"])

_ERRORS = {
    "not_found_live": "O jogo ainda não apareceu na lista ao vivo da API-Football. O coletor tenta de novo sozinho.",
    "quota_reserve": "A cota do dia da API-Football chegou à reserva. Ela zera às 21:00 de Brasília (00:00 UTC).",
    "quota_exhausted": "A cota do dia da API-Football acabou. Ela zera às 21:00 de Brasília (00:00 UTC).",
    "plan": "O plano da API-Football não dá acesso a este dado.",
    "invalid_key": "A API-Football recusou a chave. Confira em Conexões.",
    "not_configured": "Cadastre a chave da API-Football em Conexões.",
    "rate_limited": "Muitas requisições por minuto. O coletor tenta de novo na próxima volta.",
    "network": "Falha de rede ao falar com a API-Football. O coletor tenta de novo.",
    "empty": "A API-Football não devolveu dados deste jogo agora.",
    "unknown": "A API-Football devolveu um erro inesperado.",
}


def _now() -> datetime:
    return datetime.now(UTC)


class LiveMatch(BaseModel):
    match_id: int
    league: str
    kickoff_utc: datetime
    status: str
    home: str
    away: str
    home_goals: int | None
    away_goals: int | None
    tracked: bool
    # Premier League e Bundesliga: coletadas sozinhas pela Sportmonks (grátis), sem ocupar a vaga da API-Football.
    auto_source: str | None = None


class TrackView(BaseModel):
    id: int
    match_id: int
    home: str
    away: str
    league: str
    status: str
    started_at: datetime
    last_polled_at: datetime | None
    polls: int
    interval_seconds: int
    last_error: str | None
    error_message: str | None
    source: str


class LiveOverview(BaseModel):
    matches: list[LiveMatch]
    tracks: list[TrackView]
    quota_remaining: int | None
    max_active: int = live.MAX_ACTIVE_TRACKS
    interval_seconds: int = live.DEFAULT_INTERVAL_SECONDS


class TrackBody(BaseModel):
    match_id: int


def _teams(db: Any, match: Match) -> tuple[str, str]:
    home, away = db.get(Team, match.home_team_id), db.get(Team, match.away_team_id)
    return (home.name if home else "?"), (away.name if away else "?")


def _track_view(db: Any, track: LiveTrack) -> TrackView:
    match = db.get(Match, track.match_id)
    home, away = _teams(db, match) if match else ("?", "?")
    return TrackView(
        id=track.id,
        match_id=track.match_id,
        home=home,
        away=away,
        league=match.league if match else "",
        status=track.status,
        started_at=as_utc(track.started_at),
        last_polled_at=as_utc(track.last_polled_at) if track.last_polled_at else None,
        polls=track.polls,
        interval_seconds=track.interval_seconds,
        last_error=track.last_error,
        error_message=_ERRORS.get(track.last_error or "") if track.last_error else None,
        source=track.source,
    )


@router.get("")
def overview(user: UserDep, db: DbDep) -> LiveOverview:
    now = _now()
    home, away = aliased(Team), aliased(Team)
    rows = db.execute(
        select(Match, home.name, away.name)
        .join(home, home.id == Match.home_team_id)
        .join(away, away.id == Match.away_team_id)
        .where(
            Match.league.in_(list(api_football.FEED_LEAGUE_IDS)),
            Match.status.in_(("scheduled", "live")),
            Match.kickoff_utc >= now - live.GIVE_UP_AFTER,
            Match.kickoff_utc <= now + live.START_WINDOW,
        )
        .order_by(Match.kickoff_utc)
    ).all()
    tracks = list(
        db.scalars(
            select(LiveTrack).where(LiveTrack.user_id == user.id).order_by(LiveTrack.started_at.desc()).limit(10)
        )
    )
    active = {t.match_id for t in tracks if t.status == "active" and t.source == live.API_FOOTBALL_SOURCE}
    paid = api_football.paid_plan(db, now) is True

    def auto_source(m: Match) -> str | None:
        if paid and m.api_football_id is not None:
            return live.API_FOOTBALL_SOURCE
        return live.SPORTMONKS_SOURCE if m.league in sportmonks.LEAGUE_IDS else None

    if not paid:  # sem o plano pago, as competições só do ao vivo não têm coleta
        rows = [r for r in rows if r[0].league in api_football.LEAGUE_IDS]
    return LiveOverview(
        matches=[
            LiveMatch(
                match_id=m.id,
                league=m.league,
                kickoff_utc=as_utc(m.kickoff_utc),
                status=m.status,
                home=h,
                away=a,
                home_goals=m.home_goals,
                away_goals=m.away_goals,
                tracked=m.id in active,
                auto_source=auto_source(m),
            )
            for m, h, a in rows
        ],
        tracks=[_track_view(db, t) for t in tracks],
        quota_remaining=api_football.quota_left(db, now),
    )


# --- Quadro de vários jogos -------------------------------------------------------------------------------------------

BOARD_STATS = ("xg", "shots", "shots_on", "shots_in_box", "corners", "possession", "yellow", "red")
MOMENTUM_MINUTES = 15  # mini gráfico de pressão na lista (19/12/2026)
# A lista só lê o JSON das fotos mais recentes (a pressão olha 10 minutos para trás e o mini gráfico, 15); das outras,
# só minuto, período e horário (buracos na coleta). Jogo encerrado fica guardado: não muda mais.
BOARD_RECENT_SNAPS = 40
FINISHED_TTL = timedelta(minutes=30)
_FINISHED_ROWS: dict[int, tuple[datetime, "BoardRow"]] = {}
# Selos só descritivos (services/live_insights.py): Forte Pressão (momento) e Forte Superioridade (domínio
# prolongado). Não são sinal nem alerta (alertas são as regras pré-registradas, que somam no N).
BOARD_AFTER = timedelta(hours=3)
BOARD_BEFORE = timedelta(hours=3)
STALE_AFTER = timedelta(minutes=5)
RECENT_EVENT_MINUTES = 5


class BoardRow(BaseModel):
    match_id: int
    league: str
    kickoff_utc: datetime
    status: str  # live | scheduled | finished | sem dados ainda: scheduled
    minute: int | None
    period: str | None  # 1H, HT, 2H, ET, P, FT...
    home: str
    away: str
    home_goals: int | None
    away_goals: int | None
    source: str | None
    stats: dict[str, tuple[float, float]]
    pressure_now: tuple[float, float] | None
    momentum: list[tuple[int, int, int]]  # mini gráfico: (minuto, mandante, visitante), só com a bola rolando
    hot: str | None  # Forte Pressão agora: home | away
    superiority: str | None  # Forte Superioridade no jogo: home | away
    next_goal: tuple[float, float, float] | None  # mandante, visitante, nenhum (modelo ao vivo, sem a pressão)
    appm_10: tuple[float, float] | None = None  # APPM próprio dos últimos 10 minutos (filtros da lista)
    goal_10: tuple[float, float] | None = None  # chance de cada time marcar nos próximos 10 min (modelo v2)
    alerts_recent: int
    last_update: datetime | None
    # Redesenho do Ao vivo (30/11/2026): a mesma leitura da Hoje (só probabilidades), campeonato e escudos.
    probs: tuple[float, float, float] | None = None  # mandante, empate, visitante agora (modelo ao vivo v2)
    reds: tuple[int, int] = (0, 0)
    market: dict[str, Any] | None = None  # 1X2 do mercado sem margem antes do apito
    result: str | None = None  # home | draw | away, no fim
    result_prob: float | None = None  # o que o mercado dava ao resultado que saiu
    league_name: str = ""
    league_country: str = ""
    league_order: int = 50
    home_api_id: int | None = None
    away_api_id: int | None = None
    data_minutes: int = 0  # fotos do jogo (os gráficos só aparecem com algumas)
    # Redesenho de 03/12/2026 (opção B): buracos na coleta, foto atrasada e gol/vermelho dos últimos 5 minutos.
    gaps: list[tuple[int, int]] = []
    stale: bool = False  # bola rolando e a última foto tem mais de 5 min
    recent: dict[str, Any] | None = None  # {"type": "goal" | "red", "side", "minute"}
    # Selo "Chance clara" (20/12/2026): salto de xG de 0,30+ sem gol nos últimos 5 minutos; só descreve.
    big_chance: dict[str, Any] | None = None  # {"side", "minute", "xg"}


class Board(BaseModel):
    rows: list[BoardRow]
    generated_at: datetime
    strong_level: float = live_insights.STRONG_LEVEL
    strong_minutes: int = live_insights.STRONG_MINUTES
    strong_window: int = live_insights.STRONG_WINDOW
    superiority_gap: float = live_insights.SUPERIORITY_GAP
    quota_remaining: int | None


def _board_row(
    db: Any, match: Match, home: str, away: str, user_id: Any, now: datetime, ids: tuple[Any, Any] = (None, None)
) -> BoardRow:
    sources = live.sources_of(db, match.id)
    source = sources[0] if sources else None
    light: list[Any] = []
    snaps: list[LiveSnapshot] = []
    if source:
        light = list(
            db.execute(
                select(LiveSnapshot.id, LiveSnapshot.minute, LiveSnapshot.status, LiveSnapshot.captured_at)
                .where(LiveSnapshot.match_id == match.id, LiveSnapshot.source == source)
                .order_by(LiveSnapshot.captured_at)
            )
        )
        recent_ids = [r.id for r in light[-BOARD_RECENT_SNAPS:]]
        snaps = list(
            db.scalars(select(LiveSnapshot).where(LiveSnapshot.id.in_(recent_ids)).order_by(LiveSnapshot.captured_at))
        )
    last = snaps[-1] if snaps else None
    appm_10: tuple[float, float] | None = None
    goal_10: tuple[float, float] | None = None
    stats: dict[str, tuple[float, float]] = {}
    pressure_now = next_goal = None
    momentum: list[tuple[int, int, int]] = []
    hot = None
    probs_now: tuple[float, float, float] | None = None
    reds_count = (0, 0)
    recent_event: dict[str, Any] | None = None
    big_chance: dict[str, Any] | None = None
    if last is not None and source is not None:
        present = {k for side in ("home", "away") for k in last.stats.get(side, {})}
        for key in BOARD_STATS:
            if key in present:
                stats[key] = (
                    float(last.stats.get("home", {}).get(key, 0.0)),
                    float(last.stats.get("away", {}).get(key, 0.0)),
                )
        series = pressure.series(pressure.snapshot_points(snaps))
        if series:
            pressure_now = (round(series[-1].home, 1), round(series[-1].away, 1))
            momentum = [(p.minute, round(p.home), round(p.away)) for p in series[-MOMENTUM_MINUTES:]]
            hot = live_insights.strong_pressure(series)
        if last.status not in api_football.FINISHED and live_insights.has_danger(snaps):
            appm_10 = tuple(  # type: ignore[assignment]
                round(
                    sum(alerts._window_sum(snaps, side, k, last.minute) for k in live_insights.DANGER_KEYS)
                    / alerts.WINDOW,
                    2,
                )
                for side in ("home", "away")
            )
        if last.status not in api_football.FINISHED:
            events = live.events_of(db, match.id, source)
            reds = [e for e in events if e.type == "Card" and "Red" in e.detail]
            (lh, la), _ = live.prematch_lambdas(db, match)
            probs = live_model.display_probabilities(
                lh,
                la,
                last.status,
                last.minute,
                last.extra,
                last.home_goals,
                last.away_goals,
                red_home=sum(1 for e in reds if e.side == "home"),
                red_away=sum(1 for e in reds if e.side == "away"),
            )
            next_goal = (probs.next_goal_home, probs.next_goal_away, probs.no_more_goals)
            window = live_model.display_window_goals(
                lh,
                la,
                last.status,
                last.minute,
                last.extra,
                last.home_goals,
                last.away_goals,
                red_home=sum(1 for e in reds if e.side == "home"),
                red_away=sum(1 for e in reds if e.side == "away"),
            )
            goal_10 = (round(window[0], 3), round(window[1], 3)) if window else None
            probs_now = (round(probs.home, 3), round(probs.draw, 3), round(probs.away, 3))
            reds_count = (sum(1 for e in reds if e.side == "home"), sum(1 for e in reds if e.side == "away"))
            key_events = [
                e
                for e in events
                if (e.type == "Goal" and "Missed" not in e.detail) or (e.type == "Card" and "Red" in e.detail)
            ]
            if key_events and last.minute - key_events[-1].minute <= RECENT_EVENT_MINUTES:
                e = key_events[-1]
                recent_event = {"type": "goal" if e.type == "Goal" else "red", "side": e.side, "minute": e.minute}
            chances = live_insights.big_chances(snaps)
            if chances and last.minute - chances[-1][0] <= live_insights.BIG_CHANCE_SHOW_MINUTES:
                big_chance = {"minute": chances[-1][0], "side": chances[-1][1], "xg": chances[-1][2]}
    finished = match.status == "finished" or (last is not None and last.status in api_football.FINISHED)
    recent = db.scalars(
        select(AlertEvent.id).where(
            AlertEvent.match_id == match.id,
            AlertEvent.at >= now - timedelta(minutes=15),
            AlertEvent.rule_id.in_(select(AlertRule.id).where(AlertRule.user_id == user_id)),
        )
    ).all()
    from intellisports.services import games  # tardia: os jogos do dia usam o ao vivo
    from intellisports.services.leagues import ALL_LEAGUES, LIVE_ONLY_LEAGUES

    market = games._market_1x2(db, match)
    hg = last.home_goals if last else match.home_goals
    ag = last.away_goals if last else match.away_goals
    result = result_prob = None
    if finished and market and hg is not None and ag is not None:
        result = "home" if hg > ag else ("away" if ag > hg else "draw")
        result_prob = market[result]
    league = ALL_LEAGUES.get(match.league) or LIVE_ONLY_LEAGUES.get(match.league)
    return BoardRow(
        probs=probs_now,
        reds=reds_count,
        market=market,
        result=result,
        result_prob=result_prob,
        league_name=league.name if league else match.league,
        league_country=games.COUNTRY_PT.get(league.country, league.country) if league else "",
        league_order=games.LEAGUE_ORDER.get(match.league, 50),
        home_api_id=ids[0],
        away_api_id=ids[1],
        data_minutes=len(light),
        gaps=live_insights.gaps(light),
        appm_10=appm_10,
        goal_10=goal_10,
        stale=not finished and last is not None and now - as_utc(last.captured_at) > STALE_AFTER,
        recent=recent_event,
        big_chance=big_chance,
        match_id=match.id,
        league=match.league,
        kickoff_utc=as_utc(match.kickoff_utc),
        status="finished" if finished else ("live" if last is not None or match.status == "live" else "scheduled"),
        minute=last.minute if last else None,
        period=last.status if last else None,
        home=home,
        away=away,
        home_goals=last.home_goals if last else match.home_goals,
        away_goals=last.away_goals if last else match.away_goals,
        source=source,
        stats={},  # a lista não usa (a ficha do jogo tem as estatísticas)
        pressure_now=pressure_now,
        momentum=[] if finished else momentum,
        hot=hot,
        superiority=None,
        next_goal=next_goal,
        alerts_recent=len(recent),
        last_update=as_utc(last.captured_at) if last else None,
    )


@router.get("/board")
def board(user: UserDep, db: DbDep) -> Board:
    """Todos os jogos das competições coletadas: em andamento, começando nas próximas 3 horas e os encerrados do dia de
    futebol (06:00 às 05:59 de Brasília), como na tela Hoje."""
    from intellisports.services.games import football_day  # tardia: os jogos do dia usam o ao vivo

    now = _now()
    day_start, _ = football_day(now)
    home, away = aliased(Team), aliased(Team)
    leagues = list(api_football.FEED_LEAGUE_IDS) if api_football.paid_plan(db, now) else list(api_football.LEAGUE_IDS)
    rows = db.execute(
        select(Match, home.name, away.name, home.api_football_id, away.api_football_id)
        .join(home, home.id == Match.home_team_id)
        .join(away, away.id == Match.away_team_id)
        .where(
            Match.league.in_(leagues),
            Match.status.in_(("scheduled", "live", "finished")),
            Match.kickoff_utc >= min(now - BOARD_AFTER, day_start),
            Match.kickoff_utc <= now + BOARD_BEFORE,
        )
        .order_by(Match.kickoff_utc, Match.id)
    ).all()
    out = []
    for match, h, a, hid, aid in rows:
        cached = _FINISHED_ROWS.get(match.id)
        if cached is not None and match.status == "finished" and now - cached[0] < FINISHED_TTL:
            out.append(cached[1])
            continue
        row = _board_row(db, match, h, a, user.id, now, (hid, aid))
        if row.status == "finished" and match.status == "finished":
            _FINISHED_ROWS[match.id] = (now, row)
        if row.status == "finished" and row.last_update is None:
            continue  # encerrado sem nenhuma foto: não há o que mostrar ao vivo
        if row.status == "scheduled" and as_utc(match.kickoff_utc) < now - BOARD_AFTER:
            continue  # ficou "marcado" sem coleta (adiado ou fora da fonte)
        out.append(row)
    return Board(rows=out, generated_at=now, quota_remaining=api_football.quota_left(db, now))


@router.get("/count")
def live_count(user: UserDep, db: DbDep) -> dict[str, int]:
    """Quantos jogos estão rolando (menu lateral): jogos com foto nos últimos 10 minutos e bola ainda não parada no
    fim. Leve, para o menu não baixar a lista inteira em toda tela."""
    now = _now()
    last: dict[int, str] = {}
    for match_id, status_ in db.execute(
        select(LiveSnapshot.match_id, LiveSnapshot.status)
        .where(LiveSnapshot.captured_at >= now - timedelta(minutes=10))
        .order_by(LiveSnapshot.captured_at)
    ):
        last[match_id] = status_
    return {"live": sum(1 for s in last.values() if s not in api_football.FINISHED)}


@router.get("/pulse")
def live_pulse(user: UserDep, db: DbDep) -> dict[str, int]:
    """Pulso da tela ao vivo (19/12/2026): o maior id de foto e de entrada. A tela pergunta a cada poucos segundos e
    só recarrega a lista, a ficha e os alertas quando um dos dois muda (consulta mínima, pela chave primária)."""
    snap = db.scalar(select(func.max(LiveSnapshot.id))) or 0
    entry = db.scalar(select(func.max(AlertEvent.id))) or 0
    return {"snap": int(snap), "entry": int(entry)}


@router.post("/tracks", status_code=status.HTTP_201_CREATED)
def start_track(body: TrackBody, user: UserDep, db: DbDep) -> TrackView:
    try:
        track = live.start(db, user.id, body.match_id, _now())
    except live.LiveError as error:
        code = status.HTTP_404_NOT_FOUND if error.code == "not_found" else status.HTTP_409_CONFLICT
        fail(code, error.code, error.message)
    return _track_view(db, track)


@router.post("/tracks/{track_id}/stop")
def stop_track(track_id: int, user: UserDep, db: DbDep) -> TrackView:
    try:
        live.stop(db, user.id, track_id, _now())
    except live.LiveError as error:
        fail(status.HTTP_404_NOT_FOUND, error.code, error.message)
    track = db.get(LiveTrack, track_id)
    if track is None:
        fail(status.HTTP_404_NOT_FOUND, "not_found", "Acompanhamento não encontrado.")
    return _track_view(db, track)


# --- Um jogo -------------------------------------------------------------------------------------------------------


class PressureRow(BaseModel):
    minute: int
    home: float
    away: float


class ProbabilityRow(BaseModel):
    minute: int
    home: float
    draw: float
    away: float
    over_2_5: float
    next_goal_home: float
    next_goal_away: float
    no_more_goals: float


class EventRow(BaseModel):
    minute: int
    extra: int
    side: str
    type: str
    detail: str
    player: str


class WindowStat(BaseModel):
    key: str
    home_total: float
    away_total: float
    home_per_min: float | None
    away_per_min: float | None
    home_last5: float | None
    away_last5: float | None
    home_last10: float | None
    away_last10: float | None


class PlayerRow(BaseModel):
    player_id: int
    side: str
    name: str
    number: int | None
    starter: bool
    formation_field: str | None
    stats: dict[str, float]


class AlertView(BaseModel):
    id: int
    rule: str
    minute: int
    at: datetime
    message: str
    # Entradas deste jogo na ficha (19/12/2026): mercado, odd, chance da casa sem margem e situação.
    side: str | None = None
    market: str | None = None
    line: float | None = None
    odd: float | None = None
    fair: float | None = None
    status: str | None = None
    profit: float | None = None


class MarketSelection(BaseModel):
    key: str
    odd: float
    fair: float  # probabilidade do mercado sem a margem
    model: float | None  # modelo ao vivo (placar, tempo, força pré-jogo, expulsões)


class MarketRow(BaseModel):
    market: str  # 1x2 | next_goal | ou
    line: float | None
    n: int | None  # próximo gol: qual (1º, 2º...)
    overround: float  # margem da casa neste mercado
    selections: list[MarketSelection]


class MarketLive(BaseModel):
    captured_at: datetime
    minute: int | None
    blocked: bool
    rows: list[MarketRow]


class ActionRow(BaseModel):
    minute: int
    side: str
    kind: str  # shot_on | shot_off | corner
    count: int
    who: list[str] = []
    after_gap: bool = False  # somado de um trecho sem fotos: não aconteceu neste minuto


class WindowRow(BaseModel):
    key: str
    label: str
    pressure: list[float]
    dominance: float | None
    stats: dict[str, list[float]]
    possession_home: float | None
    incomplete: bool = False


class RuleProgressView(BaseModel):
    """Lista de checagem de uma regra ativa neste jogo agora (só descreve; quem decide é o motor das regras)."""

    rule_id: int
    name: str
    side: str | None
    done: int
    total: int
    items: list[tuple[str, bool]]
    fired: bool  # já disparou neste jogo


class MatchLive(BaseModel):
    market: MarketLive | None = None
    prematch: dict[str, Any] | None = None  # 1X2 do mercado sem margem antes do apito (para comparar com agora)
    formation: dict[str, str] = {}  # mandante e visitante, ex.: "4-3-3"
    actions: list[ActionRow] = []
    possession_recent: list[tuple[int, float]] = []
    peaks: list[tuple[int, str]] = []
    windows: list[WindowRow] = []
    strong_pressure: str | None = None
    superiority: str | None = None
    gaps: list[tuple[int, int]] = []  # trechos sem fotos com a bola rolando (minuto antes, minuto depois)
    match_id: int
    league: str
    home: str
    away: str
    kickoff_utc: datetime
    status: str
    minute: int | None
    home_goals: int | None
    away_goals: int | None
    last_update: datetime | None
    pressure: list[PressureRow]
    probabilities: list[ProbabilityRow]
    lambdas: tuple[float, float]
    lambdas_source: str
    events: list[EventRow]
    stats: list[WindowStat]
    alerts: list[AlertView]
    rules: list[RuleProgressView] = []
    delay_note: str
    source: str
    sources: list[str]
    players: list[PlayerRow]


STAT_ORDER = (
    "shots",
    "shots_on",
    "shots_in_box",
    "corners",
    "xg",
    "key_passes",
    "possession",
    "fouls",
    "yellow",
    "red",
    "saves",
)
DELAY_NOTES = {
    live.API_FOOTBALL_SOURCE: (
        "API-Football Pro: uma foto por minuto, com cerca de 1 minuto de atraso (medido em 25/11/2026)."
    ),
    live.SPORTMONKS_SOURCE: (
        "Sportmonks (grátis): uma foto por minuto, com cerca de 1 minuto de atraso. Sem xG e sem chutes de dentro da "
        "área no plano grátis; os chutes do time são a soma dos jogadores."
    ),
}


def _window(view: live.LiveView, side: str, key: str, minutes: int) -> float | None:
    snaps = view.snapshots
    if not snaps:
        return None
    last = snaps[-1]
    before = [s for s in snaps if s.minute <= last.minute - minutes]
    if not before or last.minute - before[-1].minute > minutes + live_insights.GAP_MINUTES:
        return None  # sem foto perto do começo da janela (buraco na coleta): o número enganaria
    return float(last.stats.get(side, {}).get(key, 0.0)) - float(before[-1].stats.get(side, {}).get(key, 0.0))


def _appm(view: live.LiveView, minute: int) -> WindowStat:
    """APPM próprio (live_insights.danger): no "total", o do jogo; nas janelas, o ritmo por minuto do trecho."""
    last = view.snapshots[-1]

    def recent(side: str, minutes: int) -> float | None:
        parts = [_window(view, side, k, minutes) for k in live_insights.DANGER_KEYS]
        return None if any(p is None for p in parts) else sum(p or 0.0 for p in parts) / minutes

    home, away = live_insights.danger(last, "home") / minute, live_insights.danger(last, "away") / minute
    return WindowStat(
        key="appm",
        home_total=home,
        away_total=away,
        home_per_min=home,
        away_per_min=away,
        home_last5=recent("home", 5),
        away_last5=recent("away", 5),
        home_last10=recent("home", 10),
        away_last10=recent("away", 10),
    )


MARKET_MAX_AGE = timedelta(minutes=3)
MARKET_SELECTIONS = {
    "1x2": ("home", "draw", "away"),
    "next_goal": ("home", "none", "away"),
    "ou": ("over", "under"),
}


def _market_live(db: Any, match: Match, data: live.LiveView) -> MarketLive | None:
    """Última foto das odds ao vivo, sem a margem, ao lado do modelo ao vivo (que não usa a pressão nem o mercado)."""
    row = db.scalar(
        select(LiveOdds).where(LiveOdds.match_id == match.id).order_by(LiveOdds.captured_at.desc()).limit(1)
    )
    if row is None or not data.snapshots:
        return None
    last = data.snapshots[-1]
    if last.status in api_football.FINISHED or abs(as_utc(row.captured_at) - as_utc(last.captured_at)) > MARKET_MAX_AGE:
        return None
    model = data.probabilities[-1] if data.probabilities else None
    model_by = {
        "1x2": {"home": model.home, "draw": model.draw, "away": model.away} if model else {},
        "next_goal": (
            {"home": model.next_goal_home, "none": model.no_more_goals, "away": model.next_goal_away} if model else {}
        ),
        "ou": {},
    }
    rows = []
    for market, keys in MARKET_SELECTIONS.items():
        quoted = (row.markets or {}).get(market)
        if not quoted:
            continue
        odds = [float(quoted[k]) for k in keys]
        fair = odds_math.fair_probabilities(odds)
        rows.append(
            MarketRow(
                market=market,
                line=quoted.get("line"),
                n=quoted.get("n"),
                overround=sum(1 / o for o in odds) - 1,
                selections=[
                    MarketSelection(key=k, odd=o, fair=f, model=model_by[market].get(k))
                    for k, o, f in zip(keys, odds, fair, strict=True)
                ],
            )
        )
    return MarketLive(captured_at=as_utc(row.captured_at), minute=row.minute, blocked=row.blocked, rows=rows)


# Chaves curtas gravadas na foto (api_football.parse_players) -> nomes usados na tela, iguais aos da Sportmonks.
PLAYER_KEYS = {
    "min": "minutes_played",
    "sh": "shots_total",
    "sho": "shots_on_target",
    "g": "goals",
    "a": "assists",
    "kp": "key_passes",
    "pas": "passes",
    "tk": "tackles",
    "duw": "duels_won",
    "drs": "dribbles_success",
    "fc": "fouls",
    "fd": "fouls_drawn",
    "yc": "yellowcards",
    "rc": "redcards",
    "sv": "saves",
    "rating": "rating",
}


def _players(db: Any, match: Match, data: live.LiveView) -> list[PlayerRow]:
    if data.source == live.SPORTMONKS_SOURCE:
        return [
            PlayerRow(
                player_id=p.player_id,
                side=p.side,
                name=p.name,
                number=p.number,
                starter=p.starter,
                formation_field=p.formation_field,
                stats=p.stats,
            )
            for p in db.scalars(select(LivePlayer).where(LivePlayer.match_id == match.id).order_by(LivePlayer.side))
        ]
    players, _ = live_insights.last_players(data.snapshots)
    rows = []
    for pid, p in players.items():
        if not pid.isdigit():
            continue
        stats = {PLAYER_KEYS[k]: float(v) for k, v in p.items() if k in PLAYER_KEYS and isinstance(v, int | float)}
        rows.append(
            PlayerRow(
                player_id=int(pid),
                side=str(p.get("side") or "home"),
                name=str(p.get("name") or "?"),
                number=p.get("num") if isinstance(p.get("num"), int) else None,
                starter=bool(p.get("xi")),
                formation_field=p.get("grid"),
                stats=stats,
            )
        )
    return rows


def _rules_progress(
    db: Any, user_id: Any, match: Match, data: live.LiveView, fired: set[int]
) -> list[RuleProgressView]:
    """Regras ativas contra a foto mais recente, com a bola rolando e na fonte das regras (API-Football)."""
    last = data.snapshots[-1] if data.snapshots else None
    if last is None or last.status in api_football.FINISHED or data.source != live.API_FOOTBALL_SOURCE:
        return []
    rules = [
        r
        for r in db.scalars(
            select(AlertRule).where(AlertRule.user_id == user_id, AlertRule.active.is_(True)).order_by(AlertRule.id)
        )
        if not alerts.is_prelive(r.config)
    ]
    favorite: str | None = None
    out = []
    for rule in rules:
        config = alerts.RuleConfig.model_validate(rule.config)
        if (config.scenarios or config.pressure_side == "favorite") and favorite is None:
            favorite = alerts.favorite_of(db, match) or "unknown"
        state = alerts.progress(config, data.snapshots, data.pressure, data.events, favorite=favorite)
        if state is None:
            continue
        out.append(
            RuleProgressView(
                rule_id=rule.id,
                name=rule.name,
                side=state.side,
                done=state.done,
                total=len(state.items),
                items=state.items,
                fired=rule.id in fired,
            )
        )
    return out


def _alert_view(db: Any, a: AlertEvent, rule: str) -> AlertView:
    result, _ = alerts.outcome(db, a)
    return AlertView(
        id=a.id,
        rule=rule,
        minute=a.minute,
        at=as_utc(a.at),
        message=a.message,
        side=a.side,
        market=a.market,
        line=a.line,
        odd=a.odd,
        fair=a.fair,
        status=journal.status_of(result, a.odd),
        profit=result,
    )


@router.get("/matches/{match_id}")
def match_live(match_id: int, user: UserDep, db: DbDep, source: str | None = None) -> MatchLive:
    match = db.get(Match, match_id)
    if match is None:
        fail(status.HTTP_404_NOT_FOUND, "not_found", "Jogo não encontrado.")
    sources = live.sources_of(db, match.id)
    if source is not None and source not in sources:
        fail(status.HTTP_404_NOT_FOUND, "no_source", "Não há dados desta fonte para este jogo.")
    data = live.view(db, match, source)
    present = {k for snap in data.snapshots for side in ("home", "away") for k in snap.stats.get(side, {})}
    last = data.snapshots[-1] if data.snapshots else None
    home, away = _teams(db, match)
    stats = []
    if last is not None:
        minute = max(1, last.minute)
        for key in STAT_ORDER:
            if key not in present:
                continue  # a fonte não entrega este dado: mostrar zero enganaria
            h = float(last.stats.get("home", {}).get(key, 0.0))
            a = float(last.stats.get("away", {}).get(key, 0.0))
            rate = key not in ("possession",)
            stats.append(
                WindowStat(
                    key=key,
                    home_total=h,
                    away_total=a,
                    home_per_min=h / minute if rate else None,
                    away_per_min=a / minute if rate else None,
                    home_last5=_window(data, "home", key, 5) if rate else None,
                    away_last5=_window(data, "away", key, 5) if rate else None,
                    home_last10=_window(data, "home", key, 10) if rate else None,
                    away_last10=_window(data, "away", key, 10) if rate else None,
                )
            )
        if live_insights.has_danger(data.snapshots):
            stats.append(_appm(data, minute))
    rule_names = {r.id: r.name for r in db.scalars(select(AlertRule).where(AlertRule.user_id == user.id))}
    alert_rows = list(
        db.scalars(
            select(AlertEvent)
            .where(AlertEvent.match_id == match_id, AlertEvent.rule_id.in_(list(rule_names) or [-1]))
            .order_by(AlertEvent.at.desc())
        )
    )
    from intellisports.services import games  # tardia: os jogos do dia usam o ao vivo

    found_gaps = live_insights.gaps(data.snapshots)
    gap_ends = {b for _, b in found_gaps}
    return MatchLive(
        market=_market_live(db, match, data),
        prematch=games._market_1x2(db, match),
        actions=[
            ActionRow(
                minute=a.minute,
                side=a.side,
                kind=a.kind,
                count=a.count,
                who=list(a.who),
                after_gap=a.minute in gap_ends,
            )
            for a in live_insights.actions(data.snapshots)
        ],
        gaps=found_gaps,
        possession_recent=live_insights.recent_possession(data.snapshots),
        peaks=live_insights.peaks(data.pressure),
        windows=[WindowRow(**w) for w in live_insights.windows(data.snapshots, data.pressure)],
        strong_pressure=live_insights.strong_pressure(data.pressure),
        superiority=live_insights.superiority(data.pressure),
        match_id=match.id,
        league=match.league,
        home=home,
        away=away,
        kickoff_utc=as_utc(match.kickoff_utc),
        status=last.status if last else match.status,
        minute=last.minute if last else None,
        home_goals=last.home_goals if last else match.home_goals,
        away_goals=last.away_goals if last else match.away_goals,
        last_update=as_utc(last.captured_at) if last else None,
        pressure=[PressureRow(minute=p.minute, home=round(p.home, 1), away=round(p.away, 1)) for p in data.pressure],
        probabilities=[
            ProbabilityRow(
                minute=p.minute,
                home=p.home,
                draw=p.draw,
                away=p.away,
                over_2_5=p.over_2_5,
                next_goal_home=p.next_goal_home,
                next_goal_away=p.next_goal_away,
                no_more_goals=p.no_more_goals,
            )
            for p in data.probabilities
        ],
        lambdas=data.lambdas,
        lambdas_source=data.lambdas_source,
        events=[
            EventRow(minute=e.minute, extra=e.extra, side=e.side, type=e.type, detail=e.detail, player=e.player)
            for e in data.events
        ],
        stats=stats,
        alerts=[_alert_view(db, a, rule_names.get(a.rule_id, "?")) for a in alert_rows],
        rules=_rules_progress(db, user.id, match, data, {a.rule_id for a in alert_rows}),
        delay_note=DELAY_NOTES.get(data.source, ""),
        source=data.source,
        sources=sources,
        players=_players(db, match, data),
        formation=live_insights.last_players(data.snapshots)[1] if data.source == live.API_FOOTBALL_SOURCE else {},
    )


@router.get("/matches/{match_id}/studies")
def match_studies(match_id: int, user: UserDep, db: DbDep) -> dict[str, Any]:
    """Em quais estudos ao vivo o jogo entra e quanto já rendeu de amostra; nenhum resultado (estudos lacrados)."""
    from intellisports.services import live_studies

    match = db.get(Match, match_id)
    if match is None:
        fail(status.HTTP_404_NOT_FOUND, "not_found", "Jogo não encontrado.")
    return live_studies.view(db, user.id, match, _now())


# --- Regras de alerta ----------------------------------------------------------------------------------------------


class RuleBody(BaseModel):
    name: str = Field(min_length=3, max_length=120)
    hypothesis: str = Field(min_length=10, max_length=2000)
    config: dict[str, Any]


class RuleView(BaseModel):
    id: int
    name: str
    hypothesis: str
    config: dict[str, Any]
    active: bool
    created_at: datetime
    alerts: int
    evaluated: int
    goal_after: int
    target: str
    with_odds: int
    settled: int
    wins: float
    profit: float
    avg_odd: float | None
    market_prob: float | None
    conditions: list[str] = []  # todas as condições em português (tela de regras, "Ver detalhes")


class RulesView(BaseModel):
    rules: list[RuleView]
    trials_in_n: int
    defaults_missing: int = 0  # regras-modelo ainda não registradas
    follow_up_minutes: int = alerts.FOLLOW_UP_MINUTES
    defaults: dict[str, Any]


def _rule_view(db: Any, rule: AlertRule) -> RuleView:
    s = alerts.rule_stats(db, rule.id)
    return RuleView(
        id=rule.id,
        name=rule.name,
        hypothesis=rule.hypothesis,
        config=rule.config,
        active=rule.active,
        created_at=as_utc(rule.created_at),
        alerts=s.alerts,
        evaluated=s.evaluated,
        goal_after=s.goal_after,
        target=(
            prelive.PreliveConfig.model_validate(rule.config).target
            if alerts.is_prelive(rule.config)
            else alerts.RuleConfig.model_validate(rule.config).target
        ),
        with_odds=s.with_odds,
        settled=s.settled,
        wins=s.wins,
        profit=round(s.profit, 3),
        avg_odd=s.avg_odd,
        market_prob=s.market_prob,
        conditions=[]
        if alerts.is_prelive(rule.config)
        else alerts.explain(alerts.RuleConfig.model_validate(rule.config)),
    )


@router.get("/rules")
def list_rules(user: UserDep, db: DbDep) -> RulesView:
    from intellisports.evaluation.trials import trial_count

    rules = list(
        db.scalars(select(AlertRule).where(AlertRule.user_id == user.id).order_by(AlertRule.created_at.desc()))
    )
    names = {r.name for r in rules}
    with alerts.snapshot_cache():
        views = [_rule_view(db, r) for r in rules]
    return RulesView(
        defaults_missing=sum(
            1 for item in [*alerts.DEFAULT_RULES, *prelive.PRELIVE_DEFAULT_RULES] if item["name"] not in names
        ),
        rules=views,
        trials_in_n=trial_count(db, user.id),
        defaults=alerts.RuleConfig().model_dump(),
    )


@router.post("/rules", status_code=status.HTTP_201_CREATED)
def create_rule(body: RuleBody, user: UserDep, db: DbDep) -> RuleView:
    """Registra a regra (pré-registro: nome, hipótese e condições). Soma no N; não dá para editar, só desligar."""
    config: BaseModel
    try:
        config = (
            prelive.PreliveConfig.model_validate(body.config)
            if alerts.is_prelive(body.config)
            else alerts.RuleConfig.model_validate(body.config)
        )
    except ValidationError as error:
        message = error.errors()[0].get("msg", "Condições inválidas.").removeprefix("Value error, ")
        fail(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_rule", message)
    rule = AlertRule(
        user_id=user.id,
        created_at=_now(),
        name=body.name.strip(),
        hypothesis=body.hypothesis.strip(),
        config=config.model_dump(),
        active=True,
    )
    db.add(rule)
    db.commit()
    return _rule_view(db, rule)


@router.post("/rules/defaults", status_code=status.HTTP_201_CREATED)
def create_default_rules(user: UserDep, db: DbDep) -> list[RuleView]:
    """Registra as regras-modelo que ainda faltam. Cada uma soma 1 no N (regra 7)."""
    created = alerts.register_defaults(db, user.id, _now()) + prelive.register_defaults(db, user.id, _now())
    return [_rule_view(db, r) for r in created]


class PreliveBacktestView(BaseModel):
    rule_id: int
    rule: str
    target: str
    official: dict[str, Any] | None
    runs: int


@router.get("/prelive/backtests")
def prelive_backtests(user: UserDep, db: DbDep) -> list[PreliveBacktestView]:
    """Resultado oficial do backtest de cada regra pré-live (vazio se ainda não rodou)."""
    from intellisports.models import PreliveBacktest

    out = []
    for rule in db.scalars(select(AlertRule).where(AlertRule.user_id == user.id).order_by(AlertRule.id)):
        if not alerts.is_prelive(rule.config):
            continue
        row = prelive_backtest.official(db, rule.id)
        runs = len(list(db.scalars(select(PreliveBacktest.id).where(PreliveBacktest.rule_id == rule.id))))
        out.append(
            PreliveBacktestView(
                rule_id=rule.id,
                rule=rule.name,
                target=prelive.PreliveConfig.model_validate(rule.config).target,
                official=row.result if row else None,
                runs=runs,
            )
        )
    return out


@router.post("/prelive/backtests/{rule_id}")
def run_prelive_backtest(rule_id: int, user: UserDep, db: DbDep) -> PreliveBacktestView:
    """Roda o backtest da regra pré-live. A primeira execução é a oficial; não soma no N (a regra já soma)."""
    rule = db.get(AlertRule, rule_id)
    if rule is None or rule.user_id != user.id or not alerts.is_prelive(rule.config):
        fail(status.HTTP_404_NOT_FOUND, "not_found", "Regra pré-live não encontrada.")
    prelive_backtest.run_rule(db, rule, _now())
    return next(v for v in prelive_backtests(user, db) if v.rule_id == rule_id)


@router.post("/rules/{rule_id}/toggle")
def toggle_rule(rule_id: int, user: UserDep, db: DbDep) -> RuleView:
    rule = db.get(AlertRule, rule_id)
    if rule is None or rule.user_id != user.id:
        fail(status.HTTP_404_NOT_FOUND, "not_found", "Regra não encontrada.")
    rule.active = not rule.active
    db.commit()
    return _rule_view(db, rule)


# --- Diário de entradas e replay -------------------------------------------------------------------------------------


class EntryView(BaseModel):
    id: int
    at: datetime
    rule_id: int
    rule: str
    match_id: int
    league: str
    home: str
    away: str
    minute: int
    score: str
    side: str | None
    market: str | None
    line: float | None
    odd: float | None
    fair: float | None
    status: str
    profit: float | None
    decided_minute: int | None = None
    decided_at: datetime | None = None
    decided_text: str | None = None
    focus_side: str | None = None
    focus_pressure: float | None = None
    focus_appm_10: float | None = None
    focus_shots_on_10: int | None = None
    focus_xg_10: float | None = None


class JournalView(BaseModel):
    entries: list[EntryView]
    cumulative: dict[int, list[dict[str, Any]]]
    rules: list[RuleView]


@router.get("/journal")
def journal_view(user: UserDep, db: DbDep, rule_id: int | None = None, today: bool = False) -> JournalView:
    """`today`: só as entradas do dia de futebol, sem as regras (o "Alertas agora" do Ao vivo; bem mais leve)."""
    if today:
        from intellisports.services.games import football_day  # tardia: os jogos do dia usam o ao vivo

        with alerts.snapshot_cache():
            rows = journal.entries(db, user.id, rule_id, since=football_day(_now())[0])
            return JournalView(entries=[EntryView(**row.__dict__) for row in rows], cumulative={}, rules=[])
    with alerts.snapshot_cache():
        rows = journal.entries(db, user.id, rule_id)
        rules = db.scalars(select(AlertRule).where(AlertRule.user_id == user.id).order_by(AlertRule.created_at))
        return JournalView(
            entries=[EntryView(**row.__dict__) for row in rows],
            cumulative=journal.cumulative(rows),
            rules=[_rule_view(db, r) for r in rules],
        )


class ReplayBody(BaseModel):
    config: dict[str, Any]
    since: datetime
    until: datetime
    leagues: list[str] | None = None


class ReplayView(BaseModel):
    summary: dict[str, Any]
    entries: list[dict[str, Any]]
    new_trial: bool
    trials_in_n: int


@router.post("/replay")
def replay_rule(body: ReplayBody, user: UserDep, db: DbDep) -> ReplayView:
    """Reprocessa uma regra nos jogos já gravados. Configuração nova (diferente das regras registradas e das já
    exploradas) soma 1 no N."""
    from intellisports.evaluation.trials import trial_count

    try:
        config = alerts.RuleConfig.model_validate(body.config)
    except ValidationError as error:
        message = error.errors()[0].get("msg", "Condições inválidas.").removeprefix("Value error, ")
        fail(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_rule", message)
    if body.until <= body.since:
        fail(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_period", "O fim do período precisa vir depois do início.")
    registered = {
        replay_service.config_hash(alerts.RuleConfig.model_validate(r.config))
        for r in db.scalars(select(AlertRule).where(AlertRule.user_id == user.id))
        if not alerts.is_prelive(r.config)
    }
    new_trial = False
    if replay_service.config_hash(config) not in registered:
        new_trial = replay_service.record_exploration(db, user.id, config, _now())
    result = replay_service.replay(db, config, body.since, body.until, body.leagues)
    return ReplayView(
        summary=result.summary(),
        entries=result.entries[-200:],
        new_trial=new_trial,
        trials_in_n=trial_count(db, user.id),
    )


@router.get("/lab")
def lab_view(user: UserDep, db: DbDep) -> dict[str, Any]:
    """Laboratório: protocolo, jogos prontos para o treino e os ciclos (candidatas, validação e veredito)."""
    from intellisports.services import lab

    return lab.view(db, user.id, _now())


@router.get("/alerts")
def recent_alerts(user: UserDep, db: DbDep) -> list[AlertView]:
    rules = {r.id: r.name for r in db.scalars(select(AlertRule).where(AlertRule.user_id == user.id))}
    if not rules:
        return []
    since = _now() - timedelta(days=2)
    return [
        AlertView(id=a.id, rule=rules[a.rule_id], minute=a.minute, at=as_utc(a.at), message=a.message)
        for a in db.scalars(
            select(AlertEvent)
            .where(AlertEvent.rule_id.in_(list(rules)), AlertEvent.at >= since)
            .order_by(AlertEvent.at.desc())
            .limit(30)
        )
    ]


@router.get("/early-corners")
def early_corners_view(db: DbDep, _: UserDep) -> dict[str, Any]:
    """Escanteio nos 10 primeiros minutos: odd da casa, estimativa pela Pinnacle e o que aconteceu (descrição)."""
    from intellisports.services import early_corners

    items = early_corners.rows(db)
    return {"summary": early_corners.summary(items), "rows": [r.__dict__ for r in items]}


@router.get("/plan")
def plan(db: DbDep, _: UserDep) -> dict[str, Any]:
    """Plano da API-Football e dias até o fim da assinatura (o Painel avisa a partir de 14 dias)."""
    from datetime import UTC, datetime

    from intellisports.services import api_football as af

    return af.plan_view(db, datetime.now(UTC))
