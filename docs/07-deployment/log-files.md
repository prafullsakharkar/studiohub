# Log files on the production server

Every container's output is written to a folder on the server, one file per service and day. The files survive a
deploy, which replaces the containers and the logs Docker keeps for them.

```text
/srv/local/code/studiohub-logs/        # LOG_FILES_DIR; by default `studiohub-logs` beside the checkout
  django-2026-12-15.log                # API requests, errors, tracebacks
  nginx-2026-12-15.log                 # browser requests, 502s
  celery-…  celery-beat-…  celery-media-…  postgres-…  redis-…
```

- **A new file every day.** The day and the times are UTC, so in India a new file starts at 05:30.
- **Kept 90 days** (`LOG_FILES_KEEP_DAYS`), then deleted, checked every hour. Only files named
  `<service>-<date>.log` are deleted. Files are not compressed, and there is no limit on their total size.
- A line is Docker's time, a space, and what the service printed.

## Reading them

```bash
cd /srv/local/code/studiohub-logs
tail -F django-$(date -u +%F).log                                   # follow today
grep -iE 'error|critical|traceback' django-*.log celery-*.log       # every day kept
grep '<request_id>' django-*.log                                    # one request
grep '" 50[0-9] ' nginx-$(date -u +%F).log                          # server errors the browsers got
grep -h ' {' django-$(date -u +%F).log | cut -d' ' -f2- | jq -R 'fromjson? | select(.level == "error")'
```

From another machine: `scp -P <ssh port> <server>:/srv/local/code/studiohub-logs/django-2026-12-15.log .`

`docker compose -p vfx-platform logs -f django` works as before, from Docker's own copy of the running container.

## Who can read them

The logs hold addresses, user ids and request paths. When Docker creates the folder, the collector gives it to the
account that owns the checkout and closes it to everyone else (`700`). To let a group read:
`chgrp <group> studiohub-logs && chmod 750 studiohub-logs`. The collector leaves a folder that root does not own as it
is, so this lasts. Do not put the folder on an open network share.

## How it works

Docker's `fluentd` logging driver sends each container's output to the `log-files` service
(`infrastructure/docker/log-files/`, [Vector](https://vector.dev)), which writes the files. It listens on the server's
loopback only (`127.0.0.1:24224`) and is on a network of its own.

- **The application does not depend on it.** When the collector is down, containers start and run, their lines wait in
  memory and are written once it is back. One line may then appear twice.
- A container that stops while the collector is down loses its waiting lines, and one that prints hundreds of lines
  and exits at once can lose the last ones. `tls-init` usually has no file: it finishes before the collector is
  ready. Read it with `docker logs vfx-platform-tls-init-1`.
- A line over 16 KB, which Docker cuts into parts, is written whole.
- Any account on the server can send lines to the loopback port, so the files are for finding faults, not evidence.
  The audit trail is in the database (`audit_logs`), and audit-grade retention still needs a central collector (TM-011).

Why not a folder mounted into the Django container: several processes would write and rotate the same file, and nginx,
PostgreSQL, Redis and the start-up output would be missing.

## When files stop growing

```bash
docker compose -p vfx-platform ps log-files
docker compose -p vfx-platform logs --tail 50 log-files     # its own output: no space left, no permission, ...
df -h /srv/local/code
```

The files grow again after `docker restart vfx-platform-log-files-1`; no other container needs a restart.
