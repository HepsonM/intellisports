"""Jogos recentes dos times de copa pela API-Football.

A tabela de frequências e as regras pré-live usam os últimos 10 jogos em casa do mandante e os 10 fora do visitante.
O banco só tem o histórico das ligas coletadas: times de fora delas (Beşiktaş na Liga Europa, um argentino na
Libertadores) ficavam com amostra zero. Aqui, para cada time que joga nas próximas 48 horas sem amostra completa no
banco, uma requisição `/fixtures?team=ID&last=20` traz os últimos jogos de qualquer competição.

- Só no plano pago (a agenda do ao vivo, que ensina o código de cada time, também só roda nele).
- No máximo uma busca por time a cada 20 horas e um teto de buscas por execução; respeita a reserva da cota.
- Gols do tempo normal (`score.fulltime`), como nos mercados de 90 minutos; prorrogação e pênaltis ficam de fora.
- Só jogos encerrados e anteriores à busca; nada do futuro entra na amostra (a frequência ainda filtra pelo apito).
"""

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from intellisports.config import Settings
from intellisports.models import Match, Team, TeamGame, as_utc
from intellisports.services import api_football
from intellisports.services.connections import API_FOOTBALL
from intellisports.services.credentials import MissingCredentialError, load_secret
from intellisports.services.http import HttpResponse, get_json

LOOKAHEAD = timedelta(hours=48)
REFETCH_AFTER = timedelta(hours=20)
LAST_GAMES = 20  # ~10 em casa e ~10 fora
SPACING_SECONDS = 1.5
MAX_FETCHES = 80  # por execução (a cada 6 horas): cabe com folga na cota do Pro
GAMES_PER_SIDE = 10
DONE = {"FT", "AET", "PEN"}


@dataclass(frozen=True)
class ParsedGame:
    fixture_id: int
    kickoff_utc: datetime
    is_home: bool
    goals_for: int
    goals_against: int
    ht_for: int | None
    ht_against: int | None
    competition: str
    opponent: str


def _goal(value: Any) -> int | None:
    return int(value) if isinstance(value, int | float) else None


def parse_games(items: list[dict[str, Any]], api_team_id: int) -> list[ParsedGame]:
    """Jogos encerrados do time, do ponto de vista dele (a favor / contra)."""
    games = []
    for item in items:
        fixture, teams = item.get("fixture") or {}, item.get("teams") or {}
        if str((fixture.get("status") or {}).get("short") or "") not in DONE:
            continue
        home, away = teams.get("home") or {}, teams.get("away") or {}
        if api_team_id not in (home.get("id"), away.get("id")):
            continue
        is_home = home.get("id") == api_team_id
        score = item.get("score") or {}
        full, half = score.get("fulltime") or {}, score.get("halftime") or {}
        goals = item.get("goals") or {}
        h, a = _goal(full.get("home")), _goal(full.get("away"))
        if h is None or a is None:  # sem o placar dos 90 minutos, o da partida (sem prorrogação, se não houve)
            h, a = _goal(goals.get("home")), _goal(goals.get("away"))
        if h is None or a is None or not fixture.get("timestamp"):
            continue
        hh, ha = _goal(half.get("home")), _goal(half.get("away"))
        games.append(
            ParsedGame(
                fixture_id=int(fixture.get("id") or 0),
                kickoff_utc=datetime.fromtimestamp(int(fixture["timestamp"]), UTC),
                is_home=is_home,
                goals_for=h if is_home else a,
                goals_against=a if is_home else h,
                ht_for=(hh if is_home else ha) if hh is not None and ha is not None else None,
                ht_against=(ha if is_home else hh) if hh is not None and ha is not None else None,
                competition=str((item.get("league") or {}).get("name") or "")[:80],
                opponent=str((away if is_home else home).get("name") or "")[:100],
            )
        )
    return games


def learn_ids(db: Session, state: api_football.FixtureState) -> None:
    """Grava o código da API-Football dos dois times de um jogo já ligado ao banco. Sem commit."""
    if not state.home_id or not state.away_id:
        return
    match = db.scalar(select(Match).where(Match.api_football_id == state.fixture_id))
    if match is None:
        return
    for team_id, api_id in ((match.home_team_id, state.home_id), (match.away_team_id, state.away_id)):
        team = db.get(Team, team_id)
        if team is not None and team.api_football_id is None:
            team.api_football_id = api_id


def db_sample(db: Session, team_id: int, home: bool, before: datetime) -> int:
    """Quantos jogos encerrados do time (em casa ou fora) o banco já tem antes do apito, até 10."""
    column = Match.home_team_id if home else Match.away_team_id
    rows = db.scalars(
        select(Match.id)
        .where(column == team_id, Match.status == "finished", Match.home_goals.is_not(None), Match.kickoff_utc < before)
        .limit(GAMES_PER_SIDE)
    )
    return len(list(rows))


def candidates(db: Session, now: datetime) -> list[Team]:
    """Times dos jogos das próximas 48 h sem amostra completa no banco e sem busca recente."""
    matches = db.scalars(
        select(Match).where(Match.kickoff_utc >= now, Match.kickoff_utc <= now + LOOKAHEAD, Match.status == "scheduled")
    ).all()
    out: dict[int, Team] = {}
    for m in sorted(matches, key=lambda m: m.kickoff_utc):
        for team_id, home in ((m.home_team_id, True), (m.away_team_id, False)):
            if team_id in out:
                continue
            team = db.get(Team, team_id)
            if team is None or team.api_football_id is None:
                continue
            if team.history_fetched_at is not None and now - as_utc(team.history_fetched_at) < REFETCH_AFTER:
                continue
            if db_sample(db, team_id, home, as_utc(m.kickoff_utc)) >= GAMES_PER_SIDE:
                continue
            out[team_id] = team
    return list(out.values())


def store(db: Session, team: Team, games: list[ParsedGame], now: datetime) -> int:
    """Grava os jogos novos do time (os já gravados ficam). Sem commit."""
    known = set(db.scalars(select(TeamGame.fixture_id).where(TeamGame.team_id == team.id)))
    added = 0
    for g in games:
        if g.fixture_id in known or g.kickoff_utc >= now:
            continue
        db.add(TeamGame(team_id=team.id, fetched_at=now, **g.__dict__))
        known.add(g.fixture_id)
        added += 1
    team.history_fetched_at = now
    return added


def run(
    db: Session,
    settings: Settings,
    now: datetime,
    fetch: Callable[..., HttpResponse] = get_json,
    pause: Callable[[float], None] = time.sleep,
) -> str:
    """Busca o histórico dos times que precisam. Devolve o resumo gravado em `job_runs`."""
    if api_football.paid_plan(db, now) is False:
        return "plano grátis: histórico dos times desligado"
    try:
        key = load_secret(db, settings, API_FOOTBALL)
    except MissingCredentialError:
        return "sem chave da API-Football"
    teams = candidates(db, now)
    fetched = added = 0
    for team in teams[:MAX_FETCHES]:
        if fetched:
            pause(SPACING_SECONDS)  # chamadas espaçadas, sem rajadas (IP compartilhado da API-Football)
        items = api_football.call(db, key, f"/fixtures?team={team.api_football_id}&last={LAST_GAMES}", now, fetch)
        try:
            added += store(db, team, parse_games(items, int(team.api_football_id or 0)), now)
            db.commit()
        except IntegrityError:  # outro processo gravou o mesmo jogo ao mesmo tempo: fica o que já está lá
            db.rollback()
        fetched += 1
    left = len(teams) - fetched
    return f"{fetched} times buscados, {added} jogos novos" + (f", {left} para a próxima" if left else "")
