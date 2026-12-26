"""Coletor ao vivo e tarefas periódicas: a cada 15 segundos, tira as fotos vencidas dos jogos acompanhados, começa o
acompanhamento automático da observação (Fase 9) e roda o Modo Automático (no papel); uma vez por dia, verifica o
drift dos componentes em operação. As tarefas de coleta (calendário, fechamento, CSVs) rodam quando vencem
(`services/collection.py`).

Roda como serviço próprio no Docker Compose (`worker-dev`), separado da API: uma coleta lenta ou uma falha da fonte
não trava o painel. Uso manual: `python -m intellisports.workers.live`.

**Vigia (30/11/2026):** em 29/11 o coletor travou em silêncio das 12:44 às 15:18 de Brasília (sem erro nem queda,
provavelmente esperando um bloqueio do banco durante uma importação grande), e 7 jogos perderam o fim. Agora:

- espera por bloqueio no banco limitada a 2 min (a consulta falha e o laço segue, em vez de esperar para sempre);
- um vigia em outra linha de execução encerra o processo se uma volta do laço passar de 20 min; o Docker o reinicia
  (`restart: unless-stopped`);
- ao iniciar, se a última tarefa registrada tem mais de 30 min, avisa no sininho de quando a quando ficou parado.
"""

import logging
import os
import threading
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from intellisports.config import get_settings
from intellisports.logging_config import configure_logging
from intellisports.models import JobRun, as_utc
from intellisports.services import (
    automation,
    collection,
    health,
    live,
    live_feed,
    observation,
    sportmonks,
    whatsapp,
)

TICK_SECONDS = 15
WATCHDOG = timedelta(minutes=20)
LOCK_TIMEOUT_MS = 120_000
GAP_TO_REPORT = timedelta(minutes=30)
logger = logging.getLogger("intellisports.worker")


class Heartbeat:
    """Batida de cada volta do laço; o vigia encerra o processo se ela parar."""

    def __init__(self) -> None:
        self.at = time.monotonic()

    def beat(self) -> None:
        self.at = time.monotonic()

    def stale(self, limit: timedelta) -> bool:
        return time.monotonic() - self.at > limit.total_seconds()


def _watch(heart: Heartbeat) -> None:
    while True:
        time.sleep(60)
        if heart.stale(WATCHDOG):
            logger.error("coletor travado: o vigia encerra o processo para o Docker reiniciar")
            os._exit(1)


def report_gap(db: Session, now: datetime) -> bool:
    """Ao iniciar: avisa se a coleta ficou parada (última tarefa registrada há mais de 30 min)."""
    last = db.scalar(select(func.max(JobRun.last_run_at)))
    if last is None or now - as_utc(last) < GAP_TO_REPORT:
        return False
    start, end = health._brasilia(last), health._brasilia(now)
    minutes = int((now - as_utc(last)).total_seconds() // 60)
    sent = health.alert(
        db,
        {
            "key": "gap",
            "title": f"Coleta parada desde {start}",  # o mesmo título para o mesmo buraco: avisa uma vez só
            "body": f"Voltou às {end}: {minutes} min sem coleta (coletor travado, Docker ou notebook desligado). "
            "Os jogos desse intervalo podem ter ficado sem fotos.",
            "link": "/dados",
        },
        now,
    )
    db.commit()
    return sent


def main() -> None:
    configure_logging()
    settings = get_settings()
    engine = create_engine(
        settings.database_url.get_secret_value(),
        pool_pre_ping=True,
        connect_args={"options": f"-c lock_timeout={LOCK_TIMEOUT_MS}"},
    )
    factory = sessionmaker(engine)
    logger.info("coletor ao vivo iniciado")
    try:
        with factory() as db:
            report_gap(db, datetime.now(UTC))
    except Exception:
        logger.exception("falha ao conferir o intervalo parado")
    heart = Heartbeat()
    threading.Thread(target=_watch, args=(heart,), daemon=True, name="vigia").start()
    while True:
        try:
            with factory() as db:
                now = datetime.now(UTC)
                observation.auto_track(db, settings, now)
                taken = live.poll_due(db, settings, now)
                live_feed.recover_finals(db, settings, now)  # antes das tarefas: a liquidação já usa a foto final
                taken += live_feed.poll_due(db, settings, now)
                taken += sportmonks.poll_due(db, settings, now)
                whatsapp.run_safely(db, settings, now)  # logo depois das fotos: as entradas ao vivo saem na hora
                placed = automation.run_auto(db, settings, now)
                automation.check_components(db, now)
                jobs = collection.run_due(db, settings, now)
                if jobs:  # Diário e múltiplas são congelados pelas tarefas: avisa sem esperar a próxima volta
                    whatsapp.run_safely(db, settings, datetime.now(UTC))
            if taken:
                logger.info("fotos ao vivo gravadas", extra={"n": taken})
            if placed:
                logger.info("apostas do Modo Automático", extra={"n": placed})
            if jobs:
                logger.info("tarefas de coleta", extra={"jobs": jobs})
        except Exception:  # o coletor nunca pode morrer por um erro pontual
            logger.exception("falha no coletor ao vivo")
        heart.beat()
        time.sleep(TICK_SECONDS)


if __name__ == "__main__":
    main()
