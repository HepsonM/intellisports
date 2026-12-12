"""Saúde da coleta e prazos dos estudos (30/11/2026).

**Saúde.** Um buraco na coleta estraga os estudos sem ninguém ver: o coletor parado à noite, uma fonte recusando,
um jogo ao vivo sem fotos, a cota acabando. `check` lista os problemas de agora, só com o banco:

- coletor parado: nenhuma tarefa registrada há 30 min (a tarefa `health` roda a cada 10 min);
- tarefa com 2+ falhas seguidas (contadas em `collection.record`);
- tarefa atrasada: sem rodar há mais de 3× o intervalo dela, mais 1 h (as com janela de horário ficam de fora);
- jogo ao vivo sem foto há 10+ min enquanto a bola rola (1º tempo, 2º tempo ou prorrogação);
- cota da API-Football abaixo de 10% do dia;
- jogo encerrado sem foto final do ao vivo e ainda sem CSV: as apostas dele esperam (até 7 dias) em vez de liquidar
  com uma foto parada no meio do jogo (correção de 12/12/2026).

A tarefa `health` avisa no sininho (tipo "Saúde da coleta") cada problema novo, no máximo uma vez a cada 6 h; o
Painel mostra a faixa enquanto o problema durar. Coletor parado só a tela vê (quem avisaria é ele mesmo).

**Prazos.** Uma vez por dia, a tarefa grava o andamento de cada estudo (`study_progress`). O ritmo é o avanço dos
últimos até 14 dias (com 2+ dias de fotos) ou, antes disso, desde o registro; a previsão é a data em que, nesse ritmo,
o estudo chega ao tamanho registrado. Só números de coleta: o resultado continua escondido até a regra de parada.
"""

import uuid
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from intellisports.models import JobRun, LiveSnapshot, Notification, SourceQuota, StudyProgress, User, as_utc
from intellisports.services import notifications

BRASILIA = ZoneInfo("America/Sao_Paulo")
COLLECTOR_STALE = timedelta(minutes=30)
LIVE_STALE = timedelta(minutes=10)
LIVE_LOOKBACK = timedelta(hours=4)
IN_PLAY = ("1H", "2H", "ET")
FAILURES_TO_ALERT = 2
QUOTA_LOW = 0.10
NOTIFY_EVERY = timedelta(hours=6)
GATED_JOBS = ("closing", "lab")  # só rodam em certas horas do dia
RATE_WINDOW_DAYS = 14


def _problem(key: str, title: str, body: str, link: str = "/dados") -> dict[str, str]:
    return {"key": key, "title": title, "body": body, "link": link}


def check(db: Session, now: datetime) -> list[dict[str, str]]:
    from intellisports.services import collection  # tardia: a coleta importa este módulo

    out: list[dict[str, str]] = []
    runs = {r.name: r for r in db.scalars(select(JobRun))}
    latest = max((as_utc(r.last_run_at) for r in runs.values()), default=None)
    if latest is not None and now - latest > COLLECTOR_STALE:
        minutes = int((now - latest).total_seconds() // 60)
        out.append(_problem("collector", "Coletor parado",
                            f"Nenhuma tarefa da coleta rodou nos últimos {minutes} min. Confira se o Docker e o "
                            "serviço worker-dev estão de pé."))  # fmt: skip
    for job in collection.JOBS:
        run = runs.get(job.name)
        if run is None:
            continue
        if (run.failures or 0) >= FAILURES_TO_ALERT:
            out.append(_problem(f"job:{job.name}", f"Coleta com falha: {job.label}",
                                f"{run.failures} falhas seguidas. Última: {run.detail}"))  # fmt: skip
        elif job.name not in GATED_JOBS and now - as_utc(run.last_run_at) > 3 * job.every + timedelta(hours=1):
            out.append(_problem(f"late:{job.name}", f"Tarefa atrasada: {job.label}",
                                f"Última execução em {_brasilia(run.last_run_at)}."))  # fmt: skip
    out.extend(_stalled_games(db, now))
    out.extend(_without_final(db, now))
    quota = db.get(SourceQuota, "api_football")
    if (
        quota is not None
        and quota.remaining is not None
        and quota.limit_day
        and now - as_utc(quota.updated_at) < timedelta(hours=2)
        and quota.remaining < QUOTA_LOW * quota.limit_day
    ):
        out.append(_problem("quota", "Cota da API-Football acabando",
                            f"Restam {quota.remaining} de {quota.limit_day} requisições hoje. O ao vivo para na "
                            "reserva; a cota renova às 21:00 de Brasília."))  # fmt: skip
    return out


def _stalled_games(db: Session, now: datetime) -> list[dict[str, str]]:
    from intellisports.models import Match, Team

    last = (
        select(LiveSnapshot.match_id, func.max(LiveSnapshot.captured_at).label("at"))
        .where(LiveSnapshot.source == "api_football", LiveSnapshot.captured_at >= now - LIVE_LOOKBACK)
        .group_by(LiveSnapshot.match_id)
        .subquery()
    )
    rows = db.execute(
        select(LiveSnapshot).join(
            last, (LiveSnapshot.match_id == last.c.match_id) & (LiveSnapshot.captured_at == last.c.at)
        )
    ).scalars()
    out = []
    for snap in rows:
        if snap.status not in IN_PLAY or now - as_utc(snap.captured_at) < LIVE_STALE:
            continue
        match = db.get(Match, snap.match_id)
        if match is None:
            continue
        home, away = db.get(Team, match.home_team_id), db.get(Team, match.away_team_id)
        name = f"{home.name if home else '?'} × {away.name if away else '?'}"
        minutes = int((now - as_utc(snap.captured_at)).total_seconds() // 60)
        body = f"Última foto há {minutes} min, aos {snap.minute}'."
        out.append(
            _problem(f"live:{snap.match_id}", f"Jogo ao vivo sem fotos: {name}", body, f"/ao-vivo?jogo={snap.match_id}")
        )
    return out


NO_FINAL_LOOKBACK = timedelta(days=3)
NO_FINAL_AFTER = timedelta(hours=3)


def _without_final(db: Session, now: datetime) -> list[dict[str, str]]:
    """Jogos encerrados com ao vivo cuja última foto não é a final e ainda sem o CSV (escanteios vazios)."""
    from intellisports.models import Match, Team
    from intellisports.services import line_value_protocol as lvp

    games = db.scalars(
        select(Match).where(
            Match.status == "finished",
            Match.kickoff_utc >= now - NO_FINAL_LOOKBACK,
            Match.kickoff_utc <= now - NO_FINAL_AFTER,
            Match.home_corners.is_(None),
        )
    ).all()
    names = []
    for match in games:
        snap, final = lvp.live_final(db, match.id)
        if snap is None or final:
            continue
        home, away = db.get(Team, match.home_team_id), db.get(Team, match.away_team_id)
        names.append(f"{home.name if home else '?'} × {away.name if away else '?'} (parou aos {snap.minute}')")
    if not names:
        return []
    body = (
        "Sem a foto final do ao vivo e ainda sem o CSV: as entradas desses jogos esperam até 7 dias pelo resultado "
        "completo, em vez de liquidar com uma foto do meio do jogo. "
        + "; ".join(names[:5])
        + (f" e mais {len(names) - 5}" if len(names) > 5 else "")
        + "."
    )
    return [_problem("no_final", f"{len(names)} jogo(s) encerrado(s) sem foto final", body)]


def _brasilia(at: datetime) -> str:
    return as_utc(at).astimezone(BRASILIA).strftime("%d/%m %H:%M")


def _user(db: Session) -> uuid.UUID | None:
    return db.scalar(select(User.id).order_by(User.created_at).limit(1))


def _notified_recently(db: Session, user_id: uuid.UUID, title: str, now: datetime) -> bool:
    return (
        db.scalar(
            select(Notification.id)
            .where(
                Notification.user_id == user_id,
                Notification.title == title[:160],
                Notification.created_at >= now - NOTIFY_EVERY,
            )  # fmt: skip
            .limit(1)
        )
        is not None
    )


def alert(db: Session, problem: dict[str, str], now: datetime) -> bool:
    """Avisa no sininho, no máximo uma vez a cada 6 h por problema. Devolve se avisou."""
    user_id = _user(db)
    if user_id is None or _notified_recently(db, user_id, problem["title"], now):
        return False
    return (
        notifications.notify(db, user_id, "health", problem["title"], problem["body"], problem["link"], now) is not None
    )


# --- Prazos dos estudos ----------------------------------------------------------------------------------------------


def _progress_items(db: Session, now: datetime) -> list[dict[str, Any]]:
    from intellisports.services import observation  # tardia: a observação importa a coleta

    user_id = _user(db)
    obs = observation.get(db, user_id) if user_id else None
    return observation.progress(observation.report(db, obs, now)) if obs else []


def snapshot(db: Session, items: list[dict[str, Any]], today: date) -> int:
    """Grava (uma vez por dia) o andamento de cada estudo; o mesmo estudo em outra fase tem outra unidade."""
    added = 0
    for item in items:
        if db.get(StudyProgress, (item["key"], item["unit"], today)) is None:
            db.add(StudyProgress(key=item["key"], unit=item["unit"], day=today, done=item["done"],
                                 target=item["target"]))  # fmt: skip
            added += 1
    return added


def forecast(db: Session, items: list[dict[str, Any]], now: datetime) -> list[dict[str, Any]]:
    """Ritmo por dia e data prevista de cada estudo (sem resultado)."""
    today = now.astimezone(BRASILIA).date()
    out = []
    for item in items:
        rate = None
        basis = None
        history = list(
            db.scalars(
                select(StudyProgress)
                .where(
                    StudyProgress.key == item["key"],
                    StudyProgress.unit == item["unit"],
                    StudyProgress.day >= today - timedelta(days=RATE_WINDOW_DAYS),
                )  # fmt: skip
                .order_by(StudyProgress.day)
            )
        )
        if item["unit"] == "dias":
            rate, basis = 1.0, "calendário"
        elif history and (today - history[0].day).days >= 2:
            rate = (item["done"] - history[0].done) / (today - history[0].day).days
            basis = f"últimos {(today - history[0].day).days} dias"
        elif item.get("phase_started_at") or item.get("registered_at"):
            # Antes, a fase de teste dividia pelos dias desde o registro (incluindo a calibração): o escanteio 10'
            # aparecia com 0,4 jogo por dia e previsão para 2028, quando o ritmo real era ~10 por dia (06/12/2026).
            start = item.get("phase_started_at") or item["registered_at"]
            days = (now - datetime.fromisoformat(start)).total_seconds() / 86400
            if days >= 1:
                label = "desde o início do teste" if item.get("phase_started_at") else "desde o registro"
                rate, basis = item["done"] / days, label
        remaining = max(item["target"] - item["done"], 0)
        eta = None
        if remaining == 0:
            eta = today
        elif rate and rate > 0:
            eta = today + timedelta(days=int(remaining / rate + 0.999))
        deadline = item.get("deadline")
        late = bool(eta and deadline and eta > date.fromisoformat(deadline)) or bool(
            remaining and (rate is not None and rate <= 0) and deadline
        )
        out.append({**item, "rate_per_day": round(rate, 2) if rate is not None else None, "rate_basis": basis,
                    "eta": eta.isoformat() if eta else None, "late": late})  # fmt: skip
    return out


TRACK_STALE = timedelta(hours=3)


def close_stale_tracks(db: Session, now: datetime) -> int:
    """Acompanhamentos (um jogo por vez) esquecidos como ativos: jogo encerrado no calendário, ou sem foto há 3 h.
    Em 29/11, com o coletor travado, 7 ficaram "ativos" e a tela Ao vivo abria um jogo de ontem."""
    from intellisports.models import LiveTrack, Match

    closed = 0
    for track in db.scalars(select(LiveTrack).where(LiveTrack.status == "active")):
        match = db.get(Match, track.match_id)
        last = db.scalar(select(func.max(LiveSnapshot.captured_at)).where(LiveSnapshot.match_id == track.match_id))
        seen = as_utc(last) if last is not None else as_utc(track.started_at)
        if match is not None and match.status == "finished":
            track.status, track.ended_at = "finished", now
        elif now - seen > TRACK_STALE:
            track.status, track.ended_at, track.last_error = "error", now, "sem fotos há 3 h"
        else:
            continue
        closed += 1
    return closed


def run(db: Session, now: datetime) -> str:
    """Tarefa a cada 10 min: avisa os problemas novos, encerra acompanhamentos esquecidos e grava o andamento do dia
    dos estudos (uma vez por dia)."""
    closed = close_stale_tracks(db, now)
    problems = [p for p in check(db, now) if p["key"] != "collector"]
    sent = sum(alert(db, p, now) for p in problems)
    today = now.astimezone(BRASILIA).date()
    saved = 0
    if db.scalar(select(func.count()).select_from(StudyProgress).where(StudyProgress.day == today)) == 0:
        saved = snapshot(db, _progress_items(db, now), today)
    db.commit()
    out = f"{len(problems)} problemas, {sent} avisos novos"
    if closed:
        out += f"; {closed} acompanhamentos esquecidos encerrados"
    return out + (f"; andamento de {saved} estudos gravado" if saved else "")
