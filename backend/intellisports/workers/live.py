"""Coletor ao vivo e tarefas periódicas: a cada 15 segundos, tira as fotos vencidas dos jogos acompanhados, começa o
acompanhamento automático da observação (Fase 9) e roda o Modo Automático (no papel); uma vez por dia, verifica o
drift dos componentes em operação. As tarefas de coleta (calendário, fechamento, CSVs) rodam quando vencem
(`services/collection.py`).

Roda como serviço próprio no Docker Compose (`worker-dev`), separado da API: uma coleta lenta ou uma falha da fonte
não trava o painel. Uso manual: `python -m intellisports.workers.live`.
"""

import logging
import time
from datetime import UTC, datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from intellisports.config import get_settings
from intellisports.logging_config import configure_logging
from intellisports.services import automation, collection, live, live_feed, observation, sportmonks

TICK_SECONDS = 15
logger = logging.getLogger("intellisports.worker")


def main() -> None:
    configure_logging()
    settings = get_settings()
    factory = sessionmaker(create_engine(settings.database_url.get_secret_value(), pool_pre_ping=True))
    logger.info("coletor ao vivo iniciado")
    while True:
        try:
            with factory() as db:
                now = datetime.now(UTC)
                observation.auto_track(db, settings, now)
                taken = live.poll_due(db, settings, now)
                taken += live_feed.poll_due(db, settings, now)
                taken += sportmonks.poll_due(db, settings, now)
                placed = automation.run_auto(db, settings, now)
                automation.check_components(db, now)
                jobs = collection.run_due(db, settings, now)
            if taken:
                logger.info("fotos ao vivo gravadas", extra={"n": taken})
            if placed:
                logger.info("apostas do Modo Automático", extra={"n": placed})
            if jobs:
                logger.info("tarefas de coleta", extra={"jobs": jobs})
        except Exception:  # o coletor nunca pode morrer por um erro pontual
            logger.exception("falha no coletor ao vivo")
        time.sleep(TICK_SECONDS)


if __name__ == "__main__":
    main()
