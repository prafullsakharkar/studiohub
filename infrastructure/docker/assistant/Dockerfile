# syntax=docker/dockerfile:1
#
# The StudioHub assistant (CR-102, docs/assistant/PLAN.md): its own packages and no code of the backend.
# Build context is the repository root.

FROM python:3.15-slim@sha256:b70a7fb3e60ceaf202ec9643be7d05cfddd334840ec58c54cda64242d743e41d AS builder

# UV_CONCURRENT_INSTALLS: see infrastructure/docker/django/Dockerfile.
ENV \
    UV_COMPILE_BYTECODE=1 \
    UV_CONCURRENT_INSTALLS=16 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv

COPY --from=ghcr.io/astral-sh/uv:0.11@sha256:77280f2f771df71f90786c314fe1bbc1e023feac652969bbf139c280babf2eb7 /uv /usr/local/bin/

WORKDIR /app
COPY assistant/pyproject.toml assistant/uv.lock ./
RUN uv sync --frozen --no-dev

FROM python:3.15-slim@sha256:b70a7fb3e60ceaf202ec9643be7d05cfddd334840ec58c54cda64242d743e41d AS runtime

ENV \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:$PATH" \
    ASSISTANT_DATA_FILE=/data/assistant.sqlite3

WORKDIR /app

# The Debian packages are named so that apt brings them to their newest security release, as in the django image.
# login.defs and passwd: CVE-2026-150246, in the base image on 2026-12-17.
# The user is not the django image's 10001: both mount the certificates, and each may read its own key only.
RUN apt-get update && apt-get install -y --no-install-recommends \
        libc-bin \
        libc6 \
        libssl3 \
        libzstd1 \
        login.defs \
        passwd \
        zlib1g \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10002 app \
    && useradd --system --uid 10002 --gid app --home-dir /app --shell /usr/sbin/nologin app \
    && install -d -o app -g app -m 0700 /data \
    && /usr/local/bin/python -m pip uninstall -y pip

COPY --from=builder /opt/venv /opt/venv
COPY assistant/studiohub_assistant ./studiohub_assistant

# The conversations: the one place the service writes, so the rest of the container can be read-only. Mount a volume here.
VOLUME /data

USER app
EXPOSE 8010

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8010/assistant/v1/health/live', timeout=3)"]

CMD ["uvicorn", "studiohub_assistant.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8010", "--no-server-header"]
