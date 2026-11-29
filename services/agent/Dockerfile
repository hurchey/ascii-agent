FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH"

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY . .
RUN uv sync --locked --no-dev

RUN useradd --system --create-home --uid 1001 agent
USER agent

CMD ["sh", "-c", "alembic upgrade head && uvicorn agent.api:app --host 0.0.0.0 --port ${PORT:-8000}"]
