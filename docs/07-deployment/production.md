# Production Deployment

## Overview

The **Production** environment hosts the live StudioHub platform used by end users. It is designed to provide high availability, scalability, security, and operational reliability.

Production deployments follow an immutable infrastructure approach where new application versions are deployed as new containers rather than modifying running services.

Every production deployment must be automated, repeatable, observable, and reversible.

Before a new environment or release takes traffic, go through the [pre-deploy checklist](pre-deploy-checklist.md): it lists what `manage.py check --deploy` enforces and the secrets to generate.

Once the environment runs, every push to `main` deploys itself: the production server pulls, builds, migrates after a backup and rolls back on failure ([`auto-deploy.md`](auto-deploy.md), [ADR-0044](../adr/ADR-0044-pull-based-production-deploys.md)).

---

# Objectives

Production deployment provides:

- High Availability
- Secure Infrastructure
- Zero-Downtime Deployment
- Automated Releases
- Monitoring & Alerting
- Disaster Recovery
- Horizontal Scalability
- Operational Reliability

---

# Production Architecture

```text
                     Internet

                         │

                    HTTPS (443)

                         │

                    Load Balancer

                         │

                         ▼

                      Nginx

         ┌───────────────┼───────────────┐

         ▼               ▼               ▼

    Backend 1      Backend 2      Backend N

         │               │               │

         └───────────────┼───────────────┘

                         ▼

                    PostgreSQL

                         │

                    Redis Cache

                         │

        ┌────────────────┼────────────────┐

        ▼                ▼                ▼

 Celery Worker     Celery Beat     Monitoring
```

---

# Infrastructure Components

Production consists of:

```text
Frontend

Nginx

Django API

PostgreSQL

Redis

Celery Workers

Celery Beat

Monitoring Stack

Backup System
```

Each component should be independently monitored.

---

# Deployment Strategy

StudioHub follows an immutable deployment model.

```text
Source Code

↓

Build Docker Images

↓

Push Registry

↓

Deploy New Containers

↓

Health Checks

↓

Switch Traffic

↓

Remove Old Containers
```

Running containers should never be modified manually.

---

# Production Configuration

Required configuration

```text
DEBUG=False

HTTPS Enabled

Secure Cookies

Production Database

Redis Enabled

Celery Enabled

Monitoring Enabled

Logging Enabled
```

Configuration must be supplied through environment variables.

---

# Infrastructure Requirements

Minimum production requirements

| Component | Requirement |
|-----------|-------------|
| CPU | Multi-Core |
| Memory | 16 GB+ |
| Storage | SSD |
| Database | PostgreSQL |
| Cache | Redis |
| Reverse Proxy | Nginx |
| SSL | Required |

Actual sizing depends on workload.

---

# SSL & HTTPS

Production must enforce:

- HTTPS Only
- HTTP → HTTPS Redirect
- TLS 1.2+
- HSTS
- Secure Cookies

Certificates should be renewed automatically.

---

# Security

Production security includes:

- HTTPS
- Secure Headers
- JWT Authentication
- MFA Support
- Secret Management
- Firewall Rules
- Private Databases
- Private Redis
- Audit Logging

Production secrets must never be stored in Git.

---

# Deployment Pipeline

```text
Merge to Main

↓

CI Pipeline

↓

Run Tests

↓

Build Images

↓

Push Registry

↓

Deploy

↓

Health Checks

↓

Smoke Tests

↓

Monitoring

↓

Release Complete
```

Every deployment should be fully automated.

---

# Health Checks

Verify:

- API Availability
- Database Connectivity
- Redis Connectivity
- Celery Workers
- Static Files
- Media Storage

Traffic should only be routed to healthy instances.

---

# Database Migrations

Migration process

```text
Backup Database

↓

Run Migrations

↓

Verify Schema

↓

Verify Application

↓

Release
```

Large migrations should be carefully planned to minimize downtime.

---

# Static Assets

The web application is built into the nginx image (`infrastructure/docker/nginx/Dockerfile`): a Node 26 stage runs
`pnpm install --frozen-lockfile` and `vite build` with pnpm 10.12.1 (the versions CI's frontend job uses), and nginx serves
the result. One origin carries the application and the API, so the browser needs no CORS and the app calls the API with
relative URLs (`VITE_API_URL` is left empty in the image). Rebuild the nginx image whenever `frontend/` changes.

What nginx sends where (`infrastructure/docker/nginx/default.conf`):

| Path | Served by | Cache | Content-Security-Policy |
|---|---|---|---|
| `/api/`, `/health/` | Django (HTTPS, verified against the internal CA) | none | `default-src 'none'` |
| `/admin/`, `/api/schema` | refused (404) | | |
| `/static/`, `/media/avatars/`, `/media/branding/` | the shared volumes | 30 days | `default-src 'none'` (media: also `sandbox`) |
| `/assets/` | the built bundles (content-hashed names) | one year, `immutable` | `default-src 'none'` |
| anything else | `index.html` (client routes) | `no-cache` | the application's policy, below |

The application's policy allows scripts, styles, images, media, fonts and connections from the same origin only, plus
`data:`/`blob:` images and media and inline styles (MUI and the animation library write them at run time). No inline
script and no `eval`: the app sets Zod to `jitless` before any schema is built (`frontend/src/core/validation/zodConfig.ts`),
and avatars without a picture show initials instead of a picture from another site (`UserAvatar`).

Django's own static files are collected by `start-prod.sh` (`collectstatic`) into the shared volume nginx serves.

# Release Version

The sign-in page shows the release the deployment runs (for example `V4.32.0 PRODUCTION`), from
`GET /api/v1/info/version/` (public; version and environment only). The version is baked into the images
built from `infrastructure/docker/django/Dockerfile` by the `APP_VERSION` build argument; the
environment is `DJANGO_ENV`. Build from the checkout you deploy, with the version from git:

```bash
APP_VERSION="$(git describe --tags)" docker compose -f infrastructure/compose/compose.yml \
  -f infrastructure/compose/compose.prod.yml --env-file infrastructure/compose/.env build
```

`git describe --tags` names a tagged release (`v4.32.0`) or a build between releases
(`v4.32.0-2-gabc1234`). Without `APP_VERSION` the page shows the environment alone (CR-66).

Build from `main` or a release tag. The release tags sit on `main`'s merge commits, which `develop`
does not contain, so on `develop` `git describe --tags` finds an older tag (`v4.30.1-38-g20f4000b`
while 4.32.0 is out).

On hosts with many CPUs, images from releases up to 4.50.0 fail to build at
`uv sync` with `No file descriptors available (os error 24)`. uv starts one bytecode-compile worker
per CPU, and the build container's soft limit is 1024 open files. Later releases cap the workers
(`UV_CONCURRENT_INSTALLS=16` in the Dockerfile's builder stage). To build an older release on such a
host, build the two Django images with a higher limit under the names compose uses, build the other
images with compose, then start with `up -d --no-build`:

```bash
B="docker buildx build --ulimit nofile=65536:524288 -f infrastructure/docker/django/Dockerfile \
  --build-arg APP_VERSION=$(git describe --tags) --load ."
$B --target app -t vfx-platform-django -t vfx-platform-celery -t vfx-platform-celery-beat -t vfx-platform-flower
$B --target worker -t vfx-platform-celery-media
```

# Database Connections

`start-prod.sh` starts uvicorn (ASGI) with `DB_CONN_MAX_AGE=0`: each request closes its PostgreSQL connection
when it ends. Under ASGI Django does not reuse a request's connection, so a lifetime above 0 leaves one open per
request until PostgreSQL refuses new clients and every request, sign-in refresh included, answers 500 (CR-64).
Leave `DB_CONN_MAX_AGE` unset in the environment: the launcher sets 0, and the Celery services keep Django's 600.

---

# Background Services

Production should continuously run:

```text
Celery Workers

Celery Beat

Notification Workers

Media Workers

Report Workers
```

Worker health should be monitored.

---

# Monitoring

Monitor:

- API Response Time
- Error Rate
- Container Health
- Database Health
- Redis Health
- Queue Length
- CPU
- Memory
- Disk Usage

Critical failures should generate immediate alerts.

---

# Logging

Production logging includes:

- Application Logs
- Access Logs
- Error Logs
- Audit Logs
- Infrastructure Logs

The stack writes every container's output to one file per service and day on the server, kept 90 days:
[`log-files.md`](log-files.md).

Logs should be centralized and retained according to policy.

---

# Scaling

Horizontal scaling

```text
Load Balancer

↓

Backend 1

Backend 2

Backend 3

↓

Shared PostgreSQL

↓

Redis
```

Application services should remain stateless.

---

# Backup

Production backups include:

- PostgreSQL
- Media Files
- Configuration
- Uploaded Assets

The database and the uploads are backed up every night: [`backups.md`](backups.md).

Backup integrity should be verified regularly.

---

# Rollback

Rollback procedure

```text
Deployment Failure

↓

Restore Previous Containers

↓

Restore Configuration

↓

Verify Health

↓

Resume Traffic
```

Rollback should be automated whenever possible.

---

# Maintenance Window

Maintenance should include:

- Security Updates
- Dependency Updates
- Database Maintenance
- Infrastructure Upgrades
- Backup Verification

Planned maintenance should be communicated in advance.

---

# Release Verification

Verify:

- Authentication
- Organization Management
- Project Management
- Background Jobs
- File Uploads
- Reports
- Notifications
- Monitoring

No release should be considered complete until verification succeeds.

---

# Best Practices

- Automate deployments.
- Use immutable containers.
- Monitor continuously.
- Keep secrets secure.
- Test rollback procedures.
- Backup before deployment.
- Review infrastructure regularly.

---

# Anti-Patterns

Avoid:

- Manual production changes
- Debug mode enabled
- Public databases
- Missing backups
- Deploying without monitoring
- Skipping rollback validation

---

# Related Documents

- overview.md
- staging.md
- ci-cd.md
- release-process.md
- migrations.md
- rollback.md
- scaling.md
- maintenance.md
- ../06-infrastructure/overview.md
- ../10-security/overview.md