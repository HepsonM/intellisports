"""Coleta automática da Fase 9: o que antes dependia de um clique ou de um script, agora roda sozinho no coletor.

Tarefas (cada uma grava a última execução em `job_runs`, mostrada na tela Observação):

- `calendar` (a cada hora): calendário e placares pelo football-data.org (5 requisições, grátis) e liquidação das
  apostas no papel.
- `closing` (uma vez por dia, depois das 06:00 UTC, só nas ligas com jogos novos): fechamento da Pinnacle pela
  OddsPapi. Gasta 1 requisição da cota mensal por liga; o histórico de cada jogo é grátis (5,5 s entre chamadas).
- `team_history` (a cada 6 horas, plano pago): últimos 20 jogos dos times de copa sem amostra no banco.
- `csv` (a cada 3 dias e meio): temporada atual do football-data.co.uk (fechamento da Betfair e da média,
  estatísticas). 5 downloads, um a cada 4 s.

A coleta das odds atuais (The Odds API) continua no clique: ela gasta créditos e só serve para registrar palpites.
Nenhuma falha de fonte derruba o coletor; o erro fica gravado como código, nunca como texto da fonte.
"""

import hashlib
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from intellisports.config import Settings
from intellisports.models import Bankroll, DataImport, JobRun, Match, as_utc
from intellisports.services import api_football, lines, oddspapi, paper_betting
from intellisports.services import football_data_co_uk as fd
from intellisports.services import football_data_org as fdorg
from intellisports.services.connections import API_FOOTBALL
from intellisports.services.credentials import MissingCredentialError, load_secret
from intellisports.services.data_import import store
from intellisports.services.http import HttpNetworkError, HttpStatusError, get_bytes
from intellisports.services.leagues import LEAGUES, League, seasons_for

logger = logging.getLogger("intellisports.collection")

RAW_DIR = Path(__file__).resolve().parents[2] / "data" / "raw"
ODDSPAPI_DIR = RAW_DIR / "oddspapi"
CSV_DIR = RAW_DIR / "football-data-co-uk"

CALENDAR_EVERY = timedelta(hours=1)
CLOSING_EVERY = timedelta(hours=20)  # uma vez por dia, com folga para não escorregar o horário
CLOSING_NOT_BEFORE_HOUR_UTC = 6  # madrugada no Brasil e na Europa: nenhum jogo ao vivo para atrasar
CSV_EVERY = timedelta(hours=84)
CSV_DELAY_SECONDS = 4.0
LIVE_SCHEDULE_EVERY = timedelta(hours=6)  # 3 requisições da API-Football (3 dias)
LAB_EVERY = timedelta(hours=20)
PLAN_STATUS_EVERY = timedelta(hours=20)  # `/status` não gasta cota
LINE_PROJECTIONS_EVERY = timedelta(hours=6)  # sem requisição: só o banco (árbitro anunciado entra na rodada seguinte)
LINE_VALUE_EVERY = timedelta(minutes=15)  # sem requisição: congela as decisões até 70 min antes e liquida
JOURNAL_EVERY = timedelta(minutes=5)  # sem requisição: decide e liquida o diário pré-live (resultado em ~15–20 min)
STRATEGY_REVIEW_EVERY = timedelta(hours=20)  # corte diário; a revisão com o Claude só uma vez por semana
CALIBRATION_EVERY = timedelta(hours=24)  # sem requisição: só as previsões já liquidadas
EARLY_ODDS_EVERY = timedelta(minutes=15)  # só os jogos com foto vencida (3 a 12 h, `live_feed.early_refresh`)
PLAYER_PROJECTIONS_EVERY = timedelta(hours=3)  # sem requisição: projeção dos jogadores dos jogos das próximas 72 h
INJURIES_EVERY = timedelta(hours=6)  # ~3 requisições: 20 jogos por consulta
PLAYER_STATS_EVERY = timedelta(hours=6)  # 1 requisição a cada 20 jogos encerrados (números por jogador)
HEALTH_EVERY = timedelta(minutes=10)  # sem requisição: avisos de saúde e andamento diário dos estudos
TEAM_HISTORY_EVERY = timedelta(hours=6)  # 1 requisição por time sem amostra, no máximo 1 por dia
LAB_HOURS_UTC = range(7, 10)  # madrugada no Brasil e manhã na Europa: nenhum jogo coletado para atrasar
FIXTURES_MAX_AGE_SECONDS = 12 * 3600
SETTLE_AFTER = timedelta(hours=3)  # o histórico da OddsPapi só atende jogos encerrados há 3 h


@dataclass(frozen=True)
class Job:
    name: str
    label: str
    every: timedelta


JOBS = (
    Job("calendar", "Calendário, placares e liquidação", CALENDAR_EVERY),
    Job("closing", "Fechamento da Pinnacle (OddsPapi)", CLOSING_EVERY),
    Job("csv", "CSVs da temporada atual (football-data.co.uk)", CSV_EVERY),
    Job("live_schedule", "Agenda do ao vivo, todas as competições (API-Football Pro)", LIVE_SCHEDULE_EVERY),
    Job("lab", "Laboratório das regras de alerta (treino e validação)", LAB_EVERY),
    Job("team_history", "Jogos recentes dos times de copa (API-Football Pro)", TEAM_HISTORY_EVERY),
    Job("plan_status", "Plano e vencimento da API-Football (aviso antes de vencer)", PLAN_STATUS_EVERY),
    Job("early_odds", "Odds pré-jogo antecipadas, próximas 48 h (API-Football Pro)", EARLY_ODDS_EVERY),
    Job("line_value", "Pré-registro do valor dos cartões (decisões e liquidação)", LINE_VALUE_EVERY),
    Job("prelive_journal", "Diário pré-live: candidatos de valor de todos os mercados", JOURNAL_EVERY),
    Job("calibration", "Calibração contínua: correção por mercado com as previsões liquidadas", CALIBRATION_EVERY),
    Job(
        "line_projections",
        "Projeção de cartões, escanteios e gols dos próximos jogos (modelos de contagem)",
        LINE_PROJECTIONS_EVERY,
    ),
    Job(
        "player_projections",
        "Projeção dos jogadores dos próximos jogos (aba Jogos de Jogadores)",
        PLAYER_PROJECTIONS_EVERY,
    ),
    Job("injuries", "Desfalques dos próximos jogos (API-Football Pro, 20 jogos por consulta)", INJURIES_EVERY),
    Job("player_stats", "Números por jogador dos jogos encerrados (API-Football Pro)", PLAYER_STATS_EVERY),
    Job("strategy_review", "Revisão das estratégias: corte automático e análise semanal", STRATEGY_REVIEW_EVERY),
    Job("health", "Saúde da coleta e prazos dos estudos (avisos e andamento diário)", HEALTH_EVERY),  # por último
)


def last_run(db: Session, name: str) -> JobRun | None:
    return db.get(JobRun, name)


def is_due(db: Session, job: Job, now: datetime) -> bool:
    run = last_run(db, job.name)
    if job.name == "closing" and now.astimezone(UTC).hour < CLOSING_NOT_BEFORE_HOUR_UTC:
        return False
    if job.name == "lab" and now.astimezone(UTC).hour not in LAB_HOURS_UTC:
        return False
    return run is None or now - as_utc(run.last_run_at) >= job.every


def record(db: Session, name: str, now: datetime, ok: bool, detail: str) -> None:
    """Grava a execução e conta as falhas seguidas; na 2ª falha seguida, avisa no sininho (saúde da coleta)."""
    from intellisports.services import health  # tardia: a saúde lê as tarefas daqui

    run = db.get(JobRun, name) or JobRun(name=name, failures=0)
    run.last_run_at, run.ok, run.detail = now, ok, detail[:500]
    run.failures = 0 if ok else (run.failures or 0) + 1
    db.merge(run)
    if run.failures == health.FAILURES_TO_ALERT:
        label = next((j.label for j in JOBS if j.name == name), name)
        body = f"{run.failures} falhas seguidas. Última: {run.detail}"
        health.alert(
            db, {"key": f"job:{name}", "title": f"Coleta com falha: {label}", "body": body, "link": "/dados"}, now
        )
    db.commit()


# --- calendário ------------------------------------------------------------------------------------------------------


def run_calendar(db: Session, settings: Settings, now: datetime, pause: Callable[[float], None] = time.sleep) -> str:
    try:
        token = load_secret(db, settings, fdorg.SOURCE)
    except MissingCredentialError:
        return "sem token do football-data.org"
    summaries = fdorg.sync_all(db, LEAGUES.values(), token, pause)
    settled = sum(paper_betting.settle(db, user_id, now) for user_id in db.scalars(select(Bankroll.user_id)))
    return f"{sum(s.fixtures for s in summaries)} jogos lidos; {settled} aposta(s) liquidada(s)"


# --- fechamento da OddsPapi ------------------------------------------------------------------------------------------


def oddspapi_ah_lines(api_key: str, raw_dir: Path = ODDSPAPI_DIR) -> dict[str, oddspapi.AhLine]:
    """As linhas de handicap asiático (IDs dos mercados), guardadas em disco num arquivo pequeno.

    A lista completa `/v4/markets` tem ~22 MB e, carregada em Python, passa dos 256 MB do coletor (o processo era
    morto e reiniciava em ciclo). Ela só é lida quando o arquivo pequeno ainda não existe, e só é pedida à fonte uma
    vez.
    """
    compact = raw_dir / "ah_lines.json"
    if compact.exists():
        data = json.loads(compact.read_text())
        return {k: oddspapi.AhLine(float(v[0]), str(v[1]), str(v[2])) for k, v in data.items()}
    path = raw_dir / "markets.json"
    if path.exists():
        markets = json.loads(path.read_text())
    else:
        markets = oddspapi.call("markets", api_key)
        raw_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(markets))
        time.sleep(oddspapi.SECONDS_BETWEEN_OTHER_CALLS)
    lines = oddspapi.ah_lines(markets)
    del markets
    compact.write_text(json.dumps({k: [v.handicap, v.home_outcome, v.away_outcome] for k, v in lines.items()}))
    return lines


def oddspapi_fixtures_loader(api_key: str, raw_dir: Path = ODDSPAPI_DIR) -> Callable[[League], object]:
    """A lista de jogos custa 1 requisição por liga: fica em disco por 12 h para que rodar de novo não gaste cota."""

    def load(league: League) -> object:
        path = raw_dir / f"fixtures_{oddspapi.TOURNAMENTS[league.id]}.json"
        if path.exists() and time.time() - path.stat().st_mtime < FIXTURES_MAX_AGE_SECONDS:
            return json.loads(path.read_text())
        body = oddspapi.call("fixtures", api_key, tournamentId=oddspapi.TOURNAMENTS[league.id])
        raw_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(body))
        return body

    return load


def leagues_with_new_games(db: Session, now: datetime) -> list[League]:
    """Ligas com jogos encerrados que a última importação da OddsPapi ainda não podia ter pego.

    A importação só atende jogos com apito há mais de 3 h; então, depois de uma importação em T, ficam pendentes os
    jogos com apito entre T − 3 h e agora − 3 h.
    """
    result = []
    for league_id in oddspapi.TOURNAMENTS:
        last = db.scalar(
            select(func.max(DataImport.imported_at)).where(
                DataImport.source == oddspapi.SOURCE, DataImport.league == league_id
            )
        )
        since = as_utc(last) - SETTLE_AFTER if last is not None else oddspapi.HISTORY_START
        pending = db.scalar(
            select(func.count())
            .select_from(Match)
            .where(
                Match.league == league_id,
                Match.status == "finished",
                Match.kickoff_utc > since,
                Match.kickoff_utc <= now - SETTLE_AFTER,
            )
        )
        if pending:
            result.append(LEAGUES[league_id])
    return result


def run_closing(db: Session, settings: Settings, now: datetime, pause: Callable[[float], None] = time.sleep) -> str:
    leagues = leagues_with_new_games(db, now)
    if not leagues:
        return "nenhum jogo novo encerrado"
    try:
        api_key = load_secret(db, settings, oddspapi.SOURCE)
    except MissingCredentialError:
        return "sem chave da OddsPapi"
    oddspapi.ensure_quota(api_key, len(leagues) + 1)  # recusa antes de gastar se a reserva não couber
    ah = oddspapi_ah_lines(api_key)
    cache = oddspapi.HistoryCache(ODDSPAPI_DIR / "historical")
    loader = oddspapi_fixtures_loader(api_key)
    parts = []
    for index, league in enumerate(leagues):
        if index:
            pause(oddspapi.SECONDS_BETWEEN_OTHER_CALLS)
        s = oddspapi.import_league(db, league, api_key, cache, ah, pause, now, fixtures_body=loader)
        parts.append(f"{league.name}: {s.downloaded} novo(s), 1X2 com fechamento {s.with_closing['1x2']}")
    return "; ".join(parts)


# --- CSVs do football-data.co.uk -------------------------------------------------------------------------------------


def _csv_path(league: League, season: str) -> Path:
    if league.calendar == "year":
        return CSV_DIR / f"{league.football_data_co_uk}.csv"
    return CSV_DIR / f"{league.football_data_co_uk}_{season.replace('/', '')[2:]}.csv"


def run_csv(
    db: Session,
    now: datetime,
    pause: Callable[[float], None] = time.sleep,
    download: Callable[[str], bytes] = get_bytes,
) -> str:
    """Baixa de novo a temporada atual de cada liga e importa só o que mudou (mesma regra do script)."""
    parts = []
    for index, league in enumerate(LEAGUES.values()):
        season = seasons_for(league)[-1]
        if index:
            pause(CSV_DELAY_SECONDS)
        try:
            raw = download(fd.file_url(league, season))
        except (HttpNetworkError, HttpStatusError):
            parts.append(f"{league.name}: falha no download")
            continue
        path = _csv_path(league, season)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        last = db.scalar(
            select(DataImport.file_sha256)
            .where(DataImport.source == fd.SOURCE, DataImport.league == league.id, DataImport.season == season)
            .order_by(DataImport.imported_at.desc())
            .limit(1)
        )
        if last == hashlib.sha256(raw).hexdigest():
            parts.append(f"{league.name}: sem mudanças")
            continue
        parsed = fd.parse_csv(fd.decode(raw), league, season)
        if not parsed.matches:
            parts.append(f"{league.name}: arquivo vazio")
            continue
        summary = store(db, league, season, parsed, raw, full=False, now=now)
        parts.append(f"{league.name}: {summary.new_matches} jogo(s) novo(s)")
    return "; ".join(parts)


# --- execução --------------------------------------------------------------------------------------------------------


def run_plan_status(db: Session, settings: Settings, now: datetime) -> str:
    try:
        key = load_secret(db, settings, API_FOOTBALL)
    except MissingCredentialError:
        return "sem chave da API-Football"
    return api_football.refresh_plan(db, key, now)


def run_due(db: Session, settings: Settings, now: datetime) -> list[str]:
    """Roda as tarefas vencidas, uma de cada vez. Devolve os nomes das que rodaram."""
    ran = []
    for job in JOBS:
        if not is_due(db, job, now):
            continue
        try:
            if job.name == "calendar":
                detail = run_calendar(db, settings, now)
            elif job.name == "closing":
                detail = run_closing(db, settings, now)
            elif job.name == "live_schedule":
                from intellisports.services import live_feed  # tardia: evita ciclo com o ao vivo

                detail = live_feed.run_schedule(db, settings, now)
            elif job.name == "lab":
                from intellisports.services import lab

                detail = lab.run(db, now)
            elif job.name == "strategy_review":
                from intellisports.services import strategy_review

                detail = strategy_review.run(db, settings, now)
            elif job.name == "plan_status":
                detail = run_plan_status(db, settings, now)
            elif job.name == "early_odds":
                from intellisports.services import live_feed as feed  # tardia: evita ciclo com o ao vivo

                detail = feed.run_early_odds(db, settings, now)
            elif job.name == "line_value":
                from intellisports.services import line_value_protocol, player_props_protocol

                detail = f"{line_value_protocol.run(db, now)} | chutes do jogador: {player_props_protocol.run(db, now)}"
            elif job.name == "prelive_journal":
                from intellisports.services import clv_protocol, multiples, prelive_journal, slow_book_protocol

                detail = (
                    f"{prelive_journal.run(db, now)} | CLV 24–48 h: {clv_protocol.run(db, now)} | "
                    f"casa lenta: {slow_book_protocol.run(db, now)} | múltiplas: {multiples.run(db, now)}"
                )
            elif job.name == "player_projections":
                from intellisports.services import player_board

                detail = player_board.refresh(db, now)
            elif job.name == "injuries":
                from intellisports.services import injuries

                detail = injuries.run(db, settings, now)
            elif job.name == "player_stats":
                from intellisports.services import player_stats

                detail = player_stats.run(db, settings, now)
            elif job.name == "health":
                from intellisports.services import health

                detail = health.run(db, now)
            elif job.name == "calibration":
                from intellisports.services import calibration

                detail = calibration.fit(db, now)
            elif job.name == "line_projections":
                detail = lines.project(db, now)
            elif job.name == "team_history":
                from intellisports.services import team_history

                detail = team_history.run(db, settings, now)
            else:
                detail = run_csv(db, now)
            record(db, job.name, now, True, detail)
        except (fdorg.FootballDataOrgError, oddspapi.OddsPapiError, api_football.ApiFootballError) as error:
            db.rollback()
            record(db, job.name, now, False, f"falha da fonte: {error.code}")
        except Exception:  # nunca derrubar o coletor; o detalhe técnico vai só para o log
            db.rollback()
            logger.exception("falha na tarefa", extra={"job": job.name})
            record(db, job.name, now, False, "falha interna (ver o log do coletor)")
        ran.append(job.name)
    return ran
