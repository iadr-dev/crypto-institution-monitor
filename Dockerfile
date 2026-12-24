# One container runs everything: data feed, Telegram bot, API and the web/mobile UIs.
FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /uvx /bin/

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/srv/.venv \
    PATH="/srv/.venv/bin:$PATH" \
    PORT=8000

WORKDIR /srv/backend
# Dependencies first (cached layer), resolved exactly from the lockfile.
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-build --no-dev

COPY backend/app app
COPY web /srv/web
COPY mobile /srv/mobile

RUN useradd --create-home appuser && mkdir -p /srv/data && chown appuser /srv/data
USER appuser

# Exactly one worker: all state lives in memory in this process.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers 1 --proxy-headers --forwarded-allow-ips='*'"]
