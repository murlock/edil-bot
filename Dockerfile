# syntax=docker/dockerfile:1

# ---------------------------------------------------------------------------
# base: uv + Python, shared by the dev and builder stages.
# ---------------------------------------------------------------------------
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS base

ENV UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# ---------------------------------------------------------------------------
# dev: all dependency groups, source bind-mounted by docker-compose.yml.
# Build with `--target dev`.
# ---------------------------------------------------------------------------
FROM base AS dev

COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --all-groups

COPY . .

CMD ["uv", "run", "-m", "bot.main"]

# ---------------------------------------------------------------------------
# builder: runtime dependencies only, bytecode-compiled.
# ---------------------------------------------------------------------------
FROM base AS builder

ENV UV_COMPILE_BYTECODE=1

COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# ---------------------------------------------------------------------------
# prod (default target): plain Python, no uv, no dev tools, non-root user.
# Must use the same Python base as `base` so the venv interpreter symlink resolves.
# ---------------------------------------------------------------------------
FROM python:3.12-slim-bookworm AS prod

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/.venv/bin:$PATH"

RUN groupadd --system --gid 1000 bot \
    && useradd --system --uid 1000 --gid bot --no-create-home --shell /usr/sbin/nologin bot

WORKDIR /app

COPY --from=builder /app/.venv /app/.venv
COPY bot/ ./bot/

USER bot

CMD ["python", "-m", "bot.main"]
