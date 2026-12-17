# syntax=docker/dockerfile:1
#
# StudioHub backend production image.
#
# Multi-stage build:
#   builder  -> installs the locked dependency set into /opt/venv with `uv`
#               (no dev group, no project install, frozen against uv.lock).
#   runtime  -> minimal image: copied venv + application source, non-root user,
#               no .env, no git metadata, no build toolchain.
#
# The lock file (uv.lock) is authoritative. No dependency resolution happens
# during production deployment.

FROM python:3.14-slim@sha256:9aaa474097d094040649f2162a627c0049b408f52138d980916788d80f04802f AS builder

# UV_CONCURRENT_INSTALLS caps uv's install and bytecode-compile workers, which default to one per CPU.
# A build container has a soft limit of 1024 open files, and on a 128-CPU host the uncapped compile
# step failed every time with "No file descriptors available (os error 24)". 16 compiles the venv in
# under a second.
ENV \
    UV_COMPILE_BYTECODE=1 \
    UV_CONCURRENT_INSTALLS=16 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

COPY --from=ghcr.io/astral-sh/uv:0.11@sha256:77280f2f771df71f90786c314fe1bbc1e023feac652969bbf139c280babf2eb7 /uv /uvx /usr/local/bin/

WORKDIR /app

# Build toolchain + headers required to compile any wheel without a prebuilt
# binary. These stay in the builder stage only.
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        gcc \
        libpq-dev \
        pkg-config \
        libldap2-dev \
        libsasl2-dev \
        libssl-dev \
    && rm -rf /var/lib/apt/lists/*

# Dependency layer (cache-friendly: source is copied afterwards).
COPY backend/pyproject.toml backend/uv.lock ./

RUN uv sync --frozen --no-install-project --no-dev

# ---------------------------------------------------------------------------

FROM python:3.14-slim@sha256:9aaa474097d094040649f2162a627c0049b408f52138d980916788d80f04802f AS runtime

ENV \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:$PATH" \
    DJANGO_SETTINGS_MODULE="config.settings.production"

WORKDIR /app

# Runtime shared libraries only. psycopg[binary]/argon2/pillow ship wheels, so
# no compiler or -dev packages are required here.
# zlib1g is named so that apt brings it to the newest security release at build time: the base image can
# lag Debian's fix (the Containers scan reported zlib1g CVE-2026-76844 / CVE-2026-85091 on 2026-11-09 while
# the fixed 1.3.1-1+deb13u1 was already published). Installing an installed package upgrades it.
# libzstd1 likewise: the scan of 2026-11-30 reported CVE-2026-124851 in the base image's 1.5.7+dfsg-1, fixed in
# Debian's 1.5.7+dfsg-1+deb13u1.
# libc6 and libc-bin likewise: the scan of 2026-12-14 reported CVE-2026-136270 (glibc) in the base image's
# 2.41-12+deb13u4, fixed in Debian's 2.41-12+deb13u6.
# login.defs and passwd likewise: CVE-2026-150246 in the base image on 2026-12-17, fixed in Debian.
RUN apt-get update && apt-get install -y --no-install-recommends \
        curl \
        libc-bin \
        libc6 \
        libssl3 \
        libzstd1 \
        login.defs \
        passwd \
        zlib1g \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --home-dir /app --shell /usr/sbin/nologin app

# The application runs from /opt/venv, which has no pip. The base image's own pip (and the copies of
# urllib3, msgpack and others vendored inside it) is not needed at runtime: remove it, so production
# has no package installer and the vulnerability scanner has nothing to report there.
RUN /usr/local/bin/python -m pip uninstall -y pip

# Reproducible dependency set produced in the builder stage.
COPY --from=builder /opt/venv /opt/venv

# Application source (build context is the repository root; see .dockerignore).
COPY backend/ ./

# Runtime entrypoint / process scripts.
COPY --chmod=755 infrastructure/docker/django/entrypoint.sh /entrypoint.sh
COPY --chmod=755 infrastructure/docker/django/start.sh /start.sh
COPY --chmod=755 infrastructure/docker/django/start-prod.sh /start-prod.sh
COPY --chmod=755 infrastructure/docker/django/start-celery.sh /start-celery.sh
COPY --chmod=755 infrastructure/docker/django/start-beat.sh /start-beat.sh
COPY --chmod=755 infrastructure/docker/django/start-flower.sh /start-flower.sh
COPY --chmod=755 infrastructure/docker/django/start-celery-media.sh /start-celery-media.sh

# Writable media/static dirs owned by the app user so collectstatic and media
# uploads work without running as root.
RUN mkdir -p /app/static /app/media \
    && chown -R app:app /app

USER app

EXPOSE 8000

ENTRYPOINT ["/entrypoint.sh"]
CMD ["/start-prod.sh"]

# ---------------------------------------------------------------------------
#
# worker -> the review media worker (review-pipeline RP-5, ADR-0040): the application image plus
#           Debian's ffmpeg, and the DejaVu font burn-ins are drawn in (RP-12,
#           REVIEW_MEDIA_BURN_IN_FONT). Only the `celery-media` service runs it (`--target worker`);
#           it consumes the `media` queue alone. The web and general worker images carry no ffmpeg.

FROM runtime AS worker

USER root

RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg \
        fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

USER app

# The release this image is (CR-66): `git describe --tags`, passed as a build argument. Last, so a new
# version reuses every cached layer above. "" when not given: the version route then names no version.
ARG APP_VERSION=""
ENV APP_VERSION=${APP_VERSION}

CMD ["/start-celery-media.sh"]

# ---------------------------------------------------------------------------
#
# The default image (no --target) stays the application image above.

FROM runtime AS app

# The release this image is (CR-66), as in the worker stage above.
ARG APP_VERSION=""
ENV APP_VERSION=${APP_VERSION}
