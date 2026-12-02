# syntax=docker/dockerfile:1
# Njord in one container: the dashboard is built with Node, then served by the API with Python.
# For running Njord on your own machine (`docker compose up`). It is not a deployment recipe:
# see security/HARDENING.md before exposing it anywhere else.

FROM node:26-slim AS dashboard
WORKDIR /build
ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0
RUN npm install --global corepack@latest && corepack enable
COPY apps/dashboard/package.json apps/dashboard/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY apps/dashboard/ ./
RUN pnpm build

FROM python:3.15-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    NJORD_DB_PATH=/data/njord.db \
    NJORD_STATIC_DIR=/app/dashboard \
    NJORD_ALLOWED_HOSTS='["localhost","127.0.0.1"]'
RUN useradd --system --uid 10001 --home-dir /nonexistent --shell /usr/sbin/nologin njord \
    && mkdir /data && chown njord /data
WORKDIR /app
# The backend is installed from its source folder so the migrations sit beside it.
COPY apps/core/pyproject.toml apps/core/alembic.ini /app/core/
COPY apps/core/njord /app/core/njord
COPY apps/core/migrations /app/core/migrations
RUN pip install --editable /app/core
COPY --from=dashboard /build/dist /app/dashboard
COPY docker/entrypoint.sh /app/entrypoint.sh
USER njord
VOLUME /data
EXPOSE 8090
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8090/api/meta/health', timeout=4)"]
ENTRYPOINT ["/app/entrypoint.sh"]
