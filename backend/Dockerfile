# syntax=docker/dockerfile:1
FROM python:3.12-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1
WORKDIR /app

FROM base AS deps
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project

# Desenvolvimento: o código entra por bind mount e o servidor recarrega a cada alteração.
FROM deps AS dev
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-install-project
CMD ["sh", "-c", "alembic upgrade head && uvicorn intellisports.api.main:app --host 0.0.0.0 --port 8000 --reload --no-access-log"]

FROM deps AS prod
COPY . .
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev \
    && useradd --system --uid 10001 app
USER app
CMD ["sh", "-c", "alembic upgrade head && uvicorn intellisports.api.main:app --host 0.0.0.0 --port 8000 --no-access-log --proxy-headers"]
