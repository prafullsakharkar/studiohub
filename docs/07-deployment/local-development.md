# Local Development

## `make up`: the dev stack against the live development database

What `make up` starts today (`infrastructure/compose/compose.yml` + `compose.dev.yml`; the sections
further down describe an older layout and older file names). On the development machine a push to `develop` deploys
this stack by itself, from the deploy checkout `../studiohub-dev`: [`dev-auto-deploy.md`](dev-auto-deploy.md).

- `django` (runserver, reloads on every change to the mounted `backend/`) on
  `http://127.0.0.1:8000`; set `DJANGO_DEV_PORT` for another port. 8001 is left to a runserver
  on the host, which `frontend/.env`'s `VITE_API_URL` names: point it at the one you use, then run
  `pnpm dev` in `frontend/`.
- `celery`, `celery-media` (ffmpeg), `celery-beat`, this stack's `redis` (Celery's broker), `mailpit`.
  Flower: `--profile monitoring`.
- Mail: every message the stack sends (password resets, notices, daily summaries) goes to `mailpit`, which keeps
  it and delivers none; read it on `http://localhost:8025` (`MAILPIT_UI_PORT`), on this machine only, because it
  holds working reset links for the development database's accounts. The compose file sets `LOCAL_MAIL_SMTP=true`
  and `EMAIL_HOST=mailpit` over `backend/.env.local`, and `FRONTEND_BASE_URL` (`DEV_FRONTEND_BASE_URL`, default
  `http://localhost`) so a reset link opens the site. A runserver on the host without `LOCAL_MAIL_SMTP` prints mail
  to its console, as before. The dev deploy restarts `django`, the Celery services and `nginx` only: after a change
  to the `mailpit` service, run `docker compose -p vfx-platform -f compose.yml -f compose.dev.yml up -d --no-deps
  mailpit` from `infrastructure/compose/` in the deploy checkout.
- `nginx` on `http://localhost` (`NGINX_DEV_PORT`, default 80; also your LAN address): the web
  application built into its image, with `/api/`, `/admin/` and `/static/` passed to runserver over
  plain HTTP (`infrastructure/docker/nginx/dev.conf`, mounted over the image's production site, which
  needs the internal TLS only `compose.prod.yml` sets up). Frontend changes need `make build`; use
  `pnpm dev` for live reload.
- Client addresses: `django` gets `TRUSTED_PROXY_IPS=172.16.0.0/12` (Docker's bridge range;
  `DEV_TRUSTED_PROXY_IPS` to change it, e.g. if Docker here uses another pool), so the security logs
  show the address nginx saw, not nginx's own. A browser on this host (`http://localhost`) shows as
  the Docker gateway (`172.x.0.1`). Rows written before this keep the proxy's address.
- No `postgres`. Every service reads `backend/.env.local`: the **live development
  database** it names, its Redis cache, and the encryption keys for the secrets stored in that
  database. `django` runs `migrate` on that database each time it starts: check
  `docker compose -f infrastructure/compose/compose.yml -f infrastructure/compose/compose.dev.yml run --rm --no-deps django python manage.py migrate --plan`
  first when a branch adds migrations.
- The containers run as you (`HOST_UID`/`HOST_GID`, exported by the `Makefile`), so uploads land in
  `backend/media` (the files the live database refers to) owned by you. Celery warns that your group
  has no entry in the container: harmless.
- The image has no dev dependencies, so `config.settings.local` loads the debug toolbar only where it
  is installed (on the host, not in the container).
- The assistant (CR-102): `--profile assistant` (or `COMPOSE_PROFILES=assistant`) adds the service
  `assistant`, which nginx serves at `/assistant/`. It reads StudioHub through `django` as the
  signed-in person and asks the model of **this host's own Ollama** (`http://ollama-host:11434`,
  Docker's host gateway, so Ollama must listen beyond `127.0.0.1`; `ASSISTANT_DEV_MODEL_URL` and
  `ASSISTANT_DEV_MODEL` to change them). StudioHub's permission `assistant.use` decides who sees it
  (superusers, and the AI Assistant check on Access → People, which needs `init_platform` on the
  database); `ASSISTANT_DEV_PEOPLE` narrows it further (default `everyone`). Its conversations are
  kept in the volume `assistant_dev_data`. Without the profile the web application shows no
  assistant.

Never run tests or checks against this stack: it is the live development database. Use the pytest
test database, or the production compose stack under its own project name.

## Overview

StudioHub provides a fully containerized local development environment using Docker and Docker Compose. The goal is to ensure every developer works with an identical environment, eliminating "works on my machine" issues.

The local environment includes all required services, allowing developers to start the complete platform with a single command.

---

# Objectives

The local development environment provides:

- Consistent Development Environment
- Fast Project Onboarding
- Hot Reloading
- Local Infrastructure
- Debugging Support
- Isolated Dependencies
- Production-like Architecture
- Easy Maintenance

---

# Development Stack

The local environment includes:

```text
React Frontend

Django Backend

PostgreSQL

Redis

Celery Worker

Celery Beat

Nginx
```

---

# Architecture

```text
Developer

↓

Docker Compose

↓

Frontend

↓

Backend

↓

PostgreSQL

↓

Redis

↓

Celery
```

---

# Prerequisites

Required software

| Software | Recommended Version |
|----------|---------------------|
| Git | Latest |
| Docker | Latest Stable |
| Docker Compose | Latest |
| VS Code | Latest |
| Make (Optional) | Latest |

---

# Repository Setup

Clone the repository

```bash
git clone <repository-url>
```

Enter the project

```bash
cd studiohub
```

---

# Environment Configuration

Create local environment configuration.

```text
backend/

.env.development
```

Typical configuration includes:

```text
SECRET_KEY

DATABASE_URL

REDIS_URL

DEBUG

EMAIL_HOST

JWT_SECRET_KEY
```

Do not commit local environment files.

---

# Starting the Application

Build all containers

```bash
docker compose -f infrastructure/compose/docker-compose.dev.yml build
```

Start services

```bash
docker compose -f infrastructure/compose/docker-compose.dev.yml up
```

Run in background

```bash
docker compose -f infrastructure/compose/docker-compose.dev.yml up -d
```

---

# Initial Setup

Execute the following steps after the first startup.

## Apply Migrations

```bash
python manage.py migrate
```

---

## Create Superuser

```bash
python manage.py createsuperuser
```

---

## Collect Static Files

```bash
python manage.py collectstatic
```

---

## Load Seed Data (Optional)

```bash
python manage.py loaddata fixtures/<fixture>.json
```

---

# Access URLs

Default URLs

| Service | URL |
|----------|-----|
| Frontend | http://localhost |
| Backend API | http://localhost/api |
| Django Admin | http://localhost/admin |
| API Documentation | http://localhost/api/docs |

---

# Hot Reload

Development supports automatic reloading.

Frontend

- React Fast Refresh

Backend

- Django Auto Reload

Changes should be reflected immediately without rebuilding containers.

---

# Running Management Commands

Execute commands inside the backend container.

Example

```bash
docker compose exec backend python manage.py migrate
```

Other examples

```bash
docker compose exec backend python manage.py shell

docker compose exec backend python manage.py test

docker compose exec backend python manage.py makemigrations
```

---

# Running Tests

Run all tests

```bash
docker compose exec backend python manage.py test
```

Run a specific app

```bash
docker compose exec backend python manage.py test apps.identity
```

---

# Background Workers

Verify Celery worker

```bash
docker compose logs celery
```

Verify Celery Beat

```bash
docker compose logs celery-beat
```

---

# Database Access

Connect to PostgreSQL

```bash
docker compose exec postgres psql -U postgres
```

Useful commands

```sql
\l

\dt

\d table_name
```

---

# Redis Access

Open Redis CLI

```bash
docker compose exec redis redis-cli
```

Verify connection

```text
PING

PONG
```

---

# Viewing Logs

Backend

```bash
docker compose logs backend
```

Frontend

```bash
docker compose logs frontend
```

All services

```bash
docker compose logs
```

Follow logs

```bash
docker compose logs -f
```

---

# Stopping Services

Stop containers

```bash
docker compose down
```

Stop and remove volumes

```bash
docker compose down -v
```

---

# Updating Dependencies

Backend

```bash
uv sync
```

Frontend

```bash
npm install
```

Rebuild containers after dependency updates.

---

# Recommended VS Code Extensions

Recommended extensions

- Python
- Ruff
- Docker
- ESLint
- Prettier
- GitLens
- PostgreSQL
- REST Client

---

# Troubleshooting

Common issues

## Container Build Failure

```bash
docker compose build --no-cache
```

---

## Migration Issues

```bash
python manage.py migrate
```

---

## Database Reset

```bash
docker compose down -v
```

Restart the application afterwards.

---

## Permission Issues

Verify Docker volume ownership and file permissions.

---

# Best Practices

- Use Docker for all development.
- Keep `.env.development` out of Git.
- Pull latest changes before starting work.
- Run migrations after model changes.
- Keep containers updated.
- Run tests before committing.

---

# Anti-Patterns

Avoid:

- Installing dependencies outside Docker
- Editing production configuration
- Sharing local databases
- Committing `.env` files
- Ignoring failed migrations
- Developing without running tests

---

# Related Documents

- overview.md
- staging.md
- production.md
- ci-cd.md
- release-process.md
- migrations.md
- rollback.md
- ../06-infrastructure/docker.md
- ../08-development/overview.md
- ../08-development/getting-started.md
```