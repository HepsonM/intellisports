"""Acompanhamento ao vivo (Fase 7): escolher um jogo, coletar fotos, montar pressão, probabilidades e alertas.

Fluxo:
1. o usuário clica em "Acompanhar" num jogo em andamento (ou que começa em até 15 minutos);
2. o coletor (`workers/live.py`) acha o jogo na lista ao vivo da API-Football (1 requisição, só na primeira vez) e,
   a cada `interval_seconds`, grava uma foto com minuto, placar, estatísticas e eventos (1 requisição);
3. a cada foto: o placar do jogo no calendário é atualizado, as regras de alerta são avaliadas e, no apito final, o
   acompanhamento termina sozinho.

No plano grátis, um jogo por vez e uma foto a cada 2 minutos (~60 requisições por jogo, de 100 por dia).
"""

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.config import Settings
from intellisports.models import LiveEvent, LiveSnapshot, LiveTrack, Match, PrematchOdds, as_utc
from intellisports.services import alerts, api_football, live_model, notifications, odds_math, pressure
from intellisports.services.connections import API_FOOTBALL
from intellisports.services.credentials import MissingCredentialError, load_secret
from intellisports.services.http import HttpResponse, get_json
from intellisports.services.the_odds_api import latest_book

logger = logging.getLogger("intellisports.live")

MAX_ACTIVE_TRACKS = 1  # plano grátis
DEFAULT_INTERVAL_SECONDS = 120
MIN_INTERVAL_SECONDS = 60
START_WINDOW = timedelta(minutes=15)  # pode acompanhar a partir de 15 minutos antes do apito
GIVE_UP_AFTER = timedelta(hours=3)  # jogo que já deve ter terminado
# Cada tentativa de achar o jogo na lista ao vivo gasta 1 requisição: sem achar em 30 minutos, desiste (antes, tentava
# por até 3 horas e podia queimar a cota do dia num jogo que a fonte não cobre).
LINK_GIVE_UP_AFTER = timedelta(minutes=30)


class LiveError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


API_FOOTBALL_SOURCE = "api_football"
SPORTMONKS_SOURCE = "sportmonks"


def active_tracks(
    db: Session, user_id: uuid.UUID | None = None, source: str | None = API_FOOTBALL_SOURCE
) -> list[LiveTrack]:
    """Acompanhamentos ativos. Por padrão, só os da API-Football (os da Sportmonks são do coletor de todas as partidas
    da Premier League e da Bundesliga e não ocupam a vaga do plano grátis)."""
    query = select(LiveTrack).where(LiveTrack.status == "active")
    if source is not None:
        query = query.where(LiveTrack.source == source)
    if user_id is not None:
        query = query.where(LiveTrack.user_id == user_id)
    return list(db.scalars(query))


def start(db: Session, user_id: uuid.UUID, match_id: int, now: datetime) -> LiveTrack:
    match = db.get(Match, match_id)
    if match is None:
        raise LiveError("not_found", "Jogo não encontrado.")
    if match.league not in api_football.LEAGUE_IDS:
        raise LiveError("unsupported", "Liga sem dados ao vivo.")
    kickoff = as_utc(match.kickoff_utc)
    if match.status in ("finished", "cancelled", "postponed") or now < kickoff - START_WINDOW:
        raise LiveError("not_live", "Só dá para acompanhar jogos em andamento ou que começam em até 15 minutos.")
    if now > kickoff + GIVE_UP_AFTER:
        raise LiveError("not_live", "Este jogo já deve ter terminado.")
    current = active_tracks(db, user_id)
    if any(t.match_id == match_id for t in current):
        return next(t for t in current if t.match_id == match_id)
    if len(current) >= MAX_ACTIVE_TRACKS:
        raise LiveError(
            "limit",
            "No plano grátis da API-Football dá para acompanhar um jogo por vez (100 requisições por dia). "
            "Pare o acompanhamento atual primeiro.",
        )
    track = LiveTrack(
        user_id=user_id,
        match_id=match_id,
        api_fixture_id=match.api_football_id,
        started_at=now,
        interval_seconds=DEFAULT_INTERVAL_SECONDS,
        status="active",
        polls=0,
    )
    db.add(track)
    db.commit()
    return track


def stop(db: Session, user_id: uuid.UUID, track_id: int, now: datetime) -> None:
    track = db.get(LiveTrack, track_id)
    if track is None or track.user_id != user_id:
        raise LiveError("not_found", "Acompanhamento não encontrado.")
    if track.status == "active":
        track.status, track.ended_at = "stopped", now
        db.commit()


def store_state(
    db: Session,
    match: Match,
    state: api_football.FixtureState,
    now: datetime,
    source: str = API_FOOTBALL_SOURCE,
    one_per_minute: bool = False,
) -> LiveSnapshot:
    """`one_per_minute`: com fotos a cada 30 s (19/12/2026), a foto do mesmo minuto (mesmo período e acréscimo)
    substitui a anterior em vez de somar outra. O banco continua com uma foto por minuto, como os índices (pressão
    sustentada conta fotos) e os estudos registrados supõem; só chega mais cedo."""
    status = state.status[:6]
    snapshot: LiveSnapshot | None = None
    if one_per_minute:
        last = db.scalars(
            select(LiveSnapshot)
            .where(LiveSnapshot.match_id == match.id, LiveSnapshot.source == source)
            .order_by(LiveSnapshot.captured_at.desc())
            .limit(1)
        ).first()
        if last is not None and (last.status, last.minute, last.extra) == (status, state.minute, state.extra):
            snapshot = last
    if snapshot is None:
        snapshot = LiveSnapshot(source=source, match_id=match.id)
        db.add(snapshot)
    snapshot.captured_at = now
    snapshot.status = status
    snapshot.minute = state.minute
    snapshot.extra = state.extra
    snapshot.home_goals = state.home_goals
    snapshot.away_goals = state.away_goals
    snapshot.stats = state.stats
    sync_events(db, match.id, state.events, now, source)
    match.home_goals, match.away_goals = state.home_goals, state.away_goals
    if state.status in api_football.FINISHED:
        match.status = "finished"
    elif state.status not in api_football.CANCELLED and state.status not in ("NS", "TBD"):
        match.status = "live"
    db.flush()
    return snapshot


RETRACTED_GOAL = "Goal retracted"  # gol que a fonte tirou da lista (anulado depois de registrado)
GOAL_FIX_MINUTES = 3  # gol novo do mesmo time até 3 minutos de distância: é correção (minuto ou autor), não anulação


def sync_events(
    db: Session, match_id: int, events: list[api_football.FixtureEvent], now: datetime, source: str
) -> tuple[int, int]:
    """Deixa os eventos gravados iguais à lista atual da fonte: (novos, retirados). Sem commit.

    A fonte corrige lances (gol anulado pelo VAR, substituição renumerada) trocando o evento na lista. Guardar só os
    novos deixava o evento antigo para sempre (ex.: dois gols do Celta num jogo que terminou 1 a 2), e os gols
    gravados alimentam o teste da pressão e a medição das regras de gol. Lista vazia não apaga nada: pode ser uma
    resposta incompleta. Um gol que some sem outro do mesmo time por perto vira "gol anulado" (tipo VAR), em vez de
    sair do banco.
    """
    stored = list(db.scalars(select(LiveEvent).where(LiveEvent.match_id == match_id, LiveEvent.source == source)))
    current = {(e.minute, e.extra, e.side, e.type, e.detail, e.player) for e in events}
    stored_keys = {(r.minute, r.extra, r.side, r.type, r.detail, r.player) for r in stored}
    new_goals = [
        e
        for e in events
        if e.type == "Goal" and (e.minute, e.extra, e.side, e.type, e.detail, e.player) not in stored_keys
    ]
    removed = 0
    if events:
        for row in stored:
            if row.detail == RETRACTED_GOAL:
                continue  # gol anulado já registrado: fica
            if (row.minute, row.extra, row.side, row.type, row.detail, row.player) in current:
                continue
            corrected = any(g.side == row.side and abs(g.minute - row.minute) <= GOAL_FIX_MINUTES for g in new_goals)
            if row.type == "Goal" and row.detail != "Missed Penalty" and not corrected:
                # A fonte tirou o gol da lista sem pôr outro perto: gol anulado. Fica registrado como lance de VAR,
                # que não conta como gol em nenhuma conta (todas filtram o tipo "Goal").
                row.type, row.detail = "Var", RETRACTED_GOAL
                continue
            db.delete(row)
            removed += 1
    known = {(e.minute, e.extra, e.side, e.type, e.detail, e.player) for e in stored}
    added = 0
    for e in events:
        key = (e.minute, e.extra, e.side, e.type, e.detail, e.player)
        if key not in known:
            db.add(
                LiveEvent(
                    source=source,
                    match_id=match_id,
                    minute=e.minute,
                    extra=e.extra,
                    side=e.side,
                    type=e.type,
                    detail=e.detail,
                    player=e.player,
                    seen_at=now,
                )
            )
            known.add(key)
            added += 1
    return added, removed


def poll(
    db: Session,
    app_settings: Settings,
    track: LiveTrack,
    now: datetime,
    fetch: Callable[..., HttpResponse] = get_json,
) -> LiveSnapshot | None:
    """Uma rodada de coleta de um jogo acompanhado. Faz commit."""
    match = db.get(Match, track.match_id)
    if match is None:
        track.status, track.ended_at = "error", now
        db.commit()
        return None
    try:
        key = load_secret(db, app_settings, API_FOOTBALL, track.user_id)
    except MissingCredentialError:
        track.last_error, track.last_polled_at = "not_configured", now
        db.commit()
        return None
    track.last_polled_at = now
    try:
        if track.api_fixture_id is None:
            track.api_fixture_id = api_football.link_live_fixture(db, match, key, now, fetch)
            if track.api_fixture_id is None:
                track.last_error = "not_found_live"
                if now > max(as_utc(match.kickoff_utc), as_utc(track.started_at)) + LINK_GIVE_UP_AFTER:
                    track.status, track.ended_at = "error", now
                db.commit()
                return None
        state = api_football.fetch_fixture(db, key, track.api_fixture_id, now, fetch)
    except api_football.ApiFootballError as error:
        track.last_error = error.code
        if error.code in ("quota_reserve", "quota_exhausted", "plan", "invalid_key"):
            track.status, track.ended_at = "error", now
            notifications.notify(
                db, track.user_id, "live", "Acompanhamento ao vivo parado", f"Motivo: {error.code}.", "/ao-vivo", now
            )
        db.commit()
        return None
    if state is None:
        track.last_error = "empty"
        db.commit()
        return None
    snapshot = store_state(db, match, state, now)
    track_polled(db, track, state, now)
    db.commit()
    alerts.evaluate_safely(db, track.user_id, match, now, API_FOOTBALL_SOURCE)
    return snapshot


def track_polled(db: Session, track: LiveTrack, state: api_football.FixtureState, now: datetime) -> None:
    """Conta a foto no acompanhamento e o encerra no apito final (sem commit)."""
    track.api_fixture_id = track.api_fixture_id or state.fixture_id
    track.polls += 1
    track.last_polled_at = now
    track.last_error = None
    if state.status in api_football.FINISHED or state.status in api_football.CANCELLED:
        track.status, track.ended_at = "finished", now
        notifications.notify(
            db,
            track.user_id,
            "live",
            "Acompanhamento encerrado",
            f"O jogo terminou {state.home_goals} × {state.away_goals}; {track.polls} fotos gravadas.",
            "/ao-vivo",
            now,
        )


def covered_by_feed(db: Session, match: Match | None, now: datetime) -> bool:
    """O coletor de vários jogos (plano pago) já tira as fotos deste jogo: o acompanhamento não chama a fonte."""
    return (
        match is not None
        and match.api_football_id is not None
        and match.league in api_football.FEED_LEAGUE_IDS
        and api_football.paid_plan(db, now) is True
    )


def poll_due(db: Session, app_settings: Settings, now: datetime, fetch: Callable[..., HttpResponse] = get_json) -> int:
    """Coleta todos os jogos acompanhados cuja próxima foto venceu. Devolve quantas fotos foram tiradas."""
    taken = 0
    for track in active_tracks(db):
        if covered_by_feed(db, db.get(Match, track.match_id), now):
            continue
        due = track.last_polled_at is None or now - as_utc(track.last_polled_at) >= timedelta(
            seconds=max(MIN_INTERVAL_SECONDS, track.interval_seconds)
        )
        if due and poll(db, app_settings, track, now, fetch) is not None:
            taken += 1
    return taken


# --- Leitura para a tela -------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class LiveView:
    snapshots: list[LiveSnapshot]
    events: list[LiveEvent]
    pressure: list[pressure.PressurePoint]
    probabilities: list[live_model.LiveProbabilities]
    lambdas: tuple[float, float]
    lambdas_source: str
    source: str = API_FOOTBALL_SOURCE


def prematch_lambdas(db: Session, match: Match) -> tuple[tuple[float, float], str]:
    """Força dos times pelo mercado (última foto de odds antes do apito, sem margem); sem odds, a média padrão."""
    snapshot = latest_book(db, match.id)
    if snapshot is not None:
        captured, book = snapshot
        prices = book.get(("market_avg", "1x2", 0.0)) or book.get(("pinnacle", "1x2", 0.0))
        if prices and captured <= as_utc(match.kickoff_utc) and set(prices) == {"home", "draw", "away"}:
            fair = odds_math.fair_probabilities([prices["home"], prices["draw"], prices["away"]])
            totals = book.get(("market_avg", "ou", 2.5)) or book.get(("pinnacle", "ou", 2.5))
            over = None
            if totals and set(totals) == {"over", "under"}:
                over = odds_math.fair_probabilities([totals["over"], totals["under"]])[0]
            return live_model.prematch_lambdas(fair[0], fair[1], fair[2], over), "odds pré-jogo sem margem"
    row = db.get(PrematchOdds, (match.id, API_FOOTBALL_SOURCE))
    if row is not None and row.books and as_utc(row.captured_at) <= as_utc(match.kickoff_utc):
        for name, label in (("pinnacle", "Pinnacle"), ("market_avg", "média das casas")):
            quoted: dict[str, dict[str, float]] = row.prices.get(name) or {}
            winner = quoted.get("1x2")
            if not winner:
                continue
            fair = odds_math.fair_probabilities([winner["home"], winner["draw"], winner["away"]])
            goals = quoted.get("ou2.5")
            over = odds_math.fair_probabilities([goals["over"], goals["under"]])[0] if goals else None
            return (
                live_model.prematch_lambdas(fair[0], fair[1], fair[2], over),
                f"odds pré-jogo sem margem ({label}, API-Football)",
            )
    return live_model.DEFAULT_LAMBDAS, "média padrão (sem odds pré-jogo deste jogo)"


def sources_of(db: Session, match_id: int) -> list[str]:
    """Fontes com fotos deste jogo, a preferida primeiro: a API-Football (tem xG e é a do protocolo v1)."""
    found = set(db.scalars(select(LiveSnapshot.source).where(LiveSnapshot.match_id == match_id).distinct()))
    return sorted(found, key=lambda s: (s != API_FOOTBALL_SOURCE, s))


def snapshots_of(db: Session, match_id: int, source: str) -> list[LiveSnapshot]:
    return list(
        db.scalars(
            select(LiveSnapshot)
            .where(LiveSnapshot.match_id == match_id, LiveSnapshot.source == source)
            .order_by(LiveSnapshot.captured_at)
        )
    )


def events_of(db: Session, match_id: int, source: str) -> list[LiveEvent]:
    return list(
        db.scalars(
            select(LiveEvent)
            .where(LiveEvent.match_id == match_id, LiveEvent.source == source)
            .order_by(LiveEvent.minute, LiveEvent.extra)
        )
    )


def view(db: Session, match: Match, source: str | None = None) -> LiveView:
    """Tudo de uma fonte só: misturar fotos de fontes diferentes inventaria saltos nas estatísticas acumuladas."""
    chosen = source or next(iter(sources_of(db, match.id)), API_FOOTBALL_SOURCE)
    snapshots = snapshots_of(db, match.id, chosen)
    events = events_of(db, match.id, chosen)
    lambdas, lambdas_label = prematch_lambdas(db, match)
    probs = []
    for snap in snapshots:
        # Só os cartões vermelhos vistos até o minuto da foto (nada do futuro).
        reds = [e for e in events if e.type == "Card" and "Red" in e.detail and e.minute <= snap.minute]
        probs.append(
            live_model.display_probabilities(
                lambdas[0],
                lambdas[1],
                snap.status,
                snap.minute,
                snap.extra,
                snap.home_goals,
                snap.away_goals,
                red_home=sum(1 for e in reds if e.side == "home"),
                red_away=sum(1 for e in reds if e.side == "away"),
                finished=snap.status in api_football.FINISHED,
            )
        )
    return LiveView(
        snapshots=snapshots,
        events=events,
        pressure=pressure.series(pressure.snapshot_points(snapshots)),
        probabilities=probs,
        lambdas=lambdas,
        lambdas_source=lambdas_label,
        source=chosen,
    )


def stats_of(snapshot: LiveSnapshot | None) -> dict[str, Any]:
    return dict(snapshot.stats) if snapshot is not None else {}
