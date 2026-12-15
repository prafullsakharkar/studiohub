# Backups on the production server

Every night the server takes an encrypted backup of the database and the uploads. `auto-deploy.sh`, which cron runs
every 2 minutes, does it on the first pass after 01:00 server time, deploys paused or not. It holds the same lock as a
deploy, so the two never overlap, and a server that was off at 01:00 catches up when it is back.

| Where | What | Kept |
|---|---|---|
| `/srv/local/code/studiohub-backups/nightly/<UTC time>/` | database and uploads, every night | 14 |
| `/srv/local/code/studiohub-backups/<UTC time>/` | database only, before a deploy that migrates | 14 |
| `DEPLOY_BACKUP_COPY_DIR/<UTC time>/` | a checked copy of each nightly backup, when set | 14 |

A folder named `<UTC time>` is always complete: a backup being written is called `<UTC time>.partial`.

## Day to day

```bash
S=~/.local/state/studiohub-deploy/bin/auto-deploy.sh
$S status       # `backup:` the last one, how old it is, and any PROBLEM
$S backup       # take one now, e.g. before work by hand on the database
```

`deploy.log` gets one `BACKUP` line a night; the details of the last one are in `nightly.log` beside it.

**When it goes wrong** a mail goes to `DEPLOY_ALERT_EMAIL` (event `BACKUP`), at most once in 20 hours. A backup that
failed is tried again every hour. Two problems leave a usable backup and are mailed all the same: too little disk space
for the uploads (the database is still saved) and a copy that could not be made. Nothing can be mailed when cron or the
whole server is down, so look at `status` now and then.

## Settings

In `~/.local/state/studiohub-deploy/config`. None is needed.

| Setting | Default | |
|---|---|---|
| `DEPLOY_BACKUP_AT` | `01:00` | server time; `off` for no nightly backup |
| `DEPLOY_BACKUP_KEEP` | `14` | nightly backups kept, here and in the copy folder |
| `DEPLOY_BACKUP_COPY_DIR` | none | a folder on another disk or server, such as a mounted NAS folder |
| `DEPLOY_BACKUP_MIN_FREE_GB` | `20` | space a backup must leave free, or the uploads are left out |
| `DEPLOY_BACKUP_TIMEOUT` | `2h` | longest a backup, and then its copy, may take |
| `DEPLOY_ALERT_ON` | includes `BACKUP` | add `BACKUP` if this is set by hand |

**Set `DEPLOY_BACKUP_COPY_DIR`.** Without it the backups are on the same disk as the database, and losing the disk loses
both. The folder must exist, be writable by the account that runs cron, and be on another disk: a network folder that is
not mounted is refused instead of filled.

## Restoring

The server can write backups but not read them. The private key (`backup-private.pem`) is kept elsewhere, so a restore
starts by bringing the two together.

**Test a backup** (monthly): copy its folder to the machine that has the key and, with `COMPOSE` naming any compose
project there that has a `postgres` service of the same major version:

```bash
COMPOSE="docker compose -f <file>" infrastructure/scripts/backup.sh verify <backup-dir> --key <dir>/backup-private.pem
```

**Restore production:** `auto-deploy.sh pause`, stop the services that write (`django`, `celery`, `celery-beat`,
`celery-media`), copy the key to the server, run the command below from the checkout, start the services again, `resume`,
and delete the key from the server. Uploads need a running `django`, or `--media-dir`.

```bash
export COMPOSE="docker compose -f infrastructure/compose/compose.yml -f infrastructure/compose/compose.prod.yml --env-file infrastructure/compose/.env"
infrastructure/scripts/backup.sh restore <backup-dir> --key backup-private.pem --yes-overwrite     # or --db NAME beside it
```

## What is not in a backup

- **`infrastructure/compose/.env`.** Keep a copy in the studio's secret store. Without its keys a restored database still
  opens, but MFA secrets, the directory password, delivery passcodes, API keys and tokens cannot be used.
- The TLS volumes (reissued when missing), Redis (cache and queues), and the log files.
- Anything written since the last backup: up to a day. Minutes would need continuous archiving, which is not set up.

Every nightly backup holds all the uploads. Once they reach tens of GB, 14 copies will not fit the disk (the space check
then leaves them out and says so), and the uploads need an incremental backup instead.
