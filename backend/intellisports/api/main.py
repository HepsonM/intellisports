"""Aplicação FastAPI."""

import logging
import time
from collections.abc import Awaitable, Callable

import redis
from fastapi import FastAPI, Request, Response
from fastapi.middleware.gzip import GZipMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from intellisports.api import (
    assistant,
    auth,
    betting,
    connections,
    data,
    entries,
    evaluation,
    explore,
    fixtures,
    games,
    lines,
    live,
    matches,
    multiples,
    notifications,
    observation,
    odds,
    onboarding,
    responsible,
    strategies,
    time_machine,
)
from intellisports.api.deps import DbDep, SettingsDep
from intellisports.logging_config import configure_logging

logger = logging.getLogger("intellisports.http")


def create_app() -> FastAPI:
    configure_logging()
    # Sem a documentação interativa pública: o painel é a única interface.
    app = FastAPI(title="IntelliSports.AI", docs_url=None, redoc_url=None, openapi_url=None)
    # Respostas grandes (jogadores, odds, histórico) comprimidas: o JSON encolhe ~5 a 8 vezes.
    app.add_middleware(GZipMiddleware, minimum_size=2048)

    @app.middleware("http")
    async def log_requests(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        started = time.perf_counter()
        response = await call_next(request)
        # Só o caminho: a query string e o corpo nunca são registrados.
        logger.info(
            "requisição",
            extra={
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
            },
        )
        return response

    @app.get("/api/health", tags=["health"])
    def health(db: DbDep, settings: SettingsDep) -> dict[str, str]:
        try:
            db.execute(text("SELECT 1"))
            database = "ok"
        except SQLAlchemyError:
            database = "error"
        redis_url = settings.redis_url.get_secret_value()
        if not redis_url:
            cache = "not_configured"
        else:
            try:
                redis.Redis.from_url(redis_url, socket_timeout=2).ping()
                cache = "ok"
            except redis.RedisError:
                cache = "error"
        return {"database": database, "redis": cache, "betting_mode": settings.betting_mode}

    app.include_router(auth.router)
    app.include_router(connections.router)
    app.include_router(onboarding.router)
    app.include_router(responsible.router)
    app.include_router(data.router)
    app.include_router(fixtures.router)
    app.include_router(evaluation.router)
    app.include_router(odds.router)
    app.include_router(betting.router)
    app.include_router(assistant.router)
    app.include_router(live.router)
    app.include_router(notifications.router)
    app.include_router(observation.router)
    app.include_router(explore.router)
    app.include_router(lines.router)
    app.include_router(entries.router)
    app.include_router(matches.router)
    app.include_router(multiples.router)
    app.include_router(strategies.router)
    app.include_router(time_machine.router)
    app.include_router(games.router)
    return app


app = create_app()
