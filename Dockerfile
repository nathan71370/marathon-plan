# One image: the web app is built, then served by the API itself.

# Built on the build machine whatever the target: the output is plain files, the same for every platform.
FROM --platform=$BUILDPLATFORM node:26-bookworm-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.15-slim-trixie AS api
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
COPY --from=ghcr.io/astral-sh/uv:0.13.15 /uv /usr/local/bin/uv
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-install-project --no-dev

FROM python:3.15-slim-trixie
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PATH="/app/.venv/bin:$PATH" \
    MARATHON_DB_PATH=/data/marathon.db MARATHON_DATA_DIR=/data \
    MARATHON_TOKEN_DIR=/data/garmin_tokens MARATHON_STATIC_DIR=/app/static
RUN useradd --system --uid 10001 --home-dir /app app && mkdir /data && chown app /data
WORKDIR /app
COPY --from=api /app/.venv ./.venv
COPY backend/app ./app
COPY backend/scripts ./scripts
COPY --from=web /web/build ./static
USER app
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
