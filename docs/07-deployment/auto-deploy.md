# Automatic deploys to production

A push to `main` deploys itself to the production server once CI has passed for it. Nobody builds, migrates or
restarts by hand. The reasons for doing it this way are in [ADR-0044](../adr/ADR-0044-pull-based-production-deploys.md).
Everything is done by `infrastructure/scripts/auto-deploy.sh`, which the server runs from cron.

## What happens after a push to `main`

1. Within 2 minutes the server sees that `main` has moved. It does nothing until GitHub reports **CI** passed for that
   commit, and **Containers** too when it ran for it. A red commit is skipped (`SKIP` in the log).
2. It checks the commit out and builds every image, with `APP_VERSION` from `git describe --tags`.
3. Before anything running is touched, it runs `check --deploy` in the new image. A change of PostgreSQL major
   version holds the deploy. A failure here leaves production as it was (`HELD` in the log).
4. When the release has migrations, it backs up the database (encrypted, to `studiohub-backups/` beside the
   checkout), then migrates. Without a backup it does not migrate and does not deploy.
5. It runs `init_platform`, recreates the changed containers and waits up to 5 minutes. Django must be healthy, and
   the site must answer with the new version and an operational status.
6. If it isn't, it puts the previous images and commit back and restarts them (`FAILED` and `rolled back` in the log).
7. Where the assistant is switched on ([INSTALL.md](../assistant/INSTALL.md)), it starts it last. If it does not start, StudioHub stays live and a `WARN` is logged and mailed; its own log is `assistant.log` in the state folder.

About 10 minutes pass from the push to the new version on the sign-in page. A failed, held or skipped commit is not
tried again until the next push to `main`, or `retry`.

## Day to day, on the server

```bash
S=~/.local/state/studiohub-deploy/bin/auto-deploy.sh
$S status                 # what is deployed, what the site says, the last pass, what was skipped, the last log lines
$S checks                 # what GitHub's checks say for main's newest commit: green, wait or red
$S pause "reason"         # stop deploying (see below)
$S resume
$S retry                  # try the skipped commit again, e.g. after fixing the environment file
$S backup                 # take the nightly backup now (backups.md)
$S alert-test             # mail a test alert to DEPLOY_ALERT_EMAIL
```

The log is `~/.local/state/studiohub-deploy/deploy.log`. It gets a line only when something happens (`WAIT`, `DEPLOY`,
`OK`, `SKIP`, `HELD`, `FAILED`, `ERROR`, `PAUSED`, ...): a pass that finds nothing new writes nothing there. Each
step's output is beside it: `build.log`, `check.log`, `backup.log`, `migrate.log`, `init_platform.log`, `up.log`.
The application's own logs are in [`log-files.md`](log-files.md).

`cron.log` gets only what a pass writes to its error output, so it stays empty while all is well. To see that cron
runs, look at `last-pass`: the time and outcome of the last pass (`up to date: main is 12e16ccd, deployed`,
`waiting for the checks of ...`, `paused: ...`), overwritten every 2 minutes. `status` prints it as `last pass`, and
says so when no pass has run for over 5 minutes.

The same pass takes the nightly backup: [`backups.md`](backups.md).

## Alerts by mail

With `DEPLOY_ALERT_EMAIL` in the state folder's `config`, the server mails what went wrong:

```bash
DEPLOY_ALERT_EMAIL=ops@intra.example.com          # one address, or several separated by commas
DEPLOY_ALERT_ON="HELD FAILED SKIP ERROR WARN BACKUP"  # the default; add OK to hear of every deploy
```

| Event | When |
|---|---|
| `HELD` | The build, `check --deploy`, the migration list or the backup failed, or PostgreSQL changes major version. Production is untouched. |
| `FAILED` | `migrate` failed, or the new stack did not become healthy and was rolled back. The mail says whether the rollback became healthy. |
| `SKIP` | GitHub's checks failed for `main`'s newest commit, so it is not deployed. |
| `ERROR` | The checks could not be read, or the checkout has local changes, for 5 passes in a row (10 minutes). Once per commit. |
| `WARN` | `init_platform` failed; the deploy went on. |
| `OK` | A deploy went live. Off unless added to `DEPLOY_ALERT_ON`. |

Each mail carries the commit, what runs now, what the site answers, the last 25 lines of `deploy.log` and the end of
the step's own log (`check.log`, `migrate.log`, ...) when there is one. It is sent by Django in a one-off container of
the django image (`compose run --entrypoint python`, without waiting for the database), so the `EMAIL_*` settings and
`DEFAULT_FROM_EMAIL` of `infrastructure/compose/.env` apply, and it goes out even when PostgreSQL is down. The relay
must accept the address: a relay that only delivers to its own domains refuses the others ("Relay access denied").
A mail that cannot be sent within 2 minutes is noted in the log (`alert (...) NOT mailed`, details in `alert.log`) and
never stops a deploy or a rollback.

`auto-deploy.sh alert-test` mails a test alert; `status` shows where alerts go.

## Releases that need a step by hand

Read the release's entry in [`pre-deploy-checklist.md`](pre-deploy-checklist.md) before merging to `main`. When it
asks for something the script cannot do, such as a new setting in `infrastructure/compose/.env`, an audit before a
migration, or a PostgreSQL major upgrade:

1. `pause` on the server before the merge to `main` is pushed;
2. merge and push; do the step by hand;
3. `resume`. The next pass deploys `main`.

If the step was forgotten, the deploy usually holds by itself (a missing setting fails `check --deploy`). Then fix
the environment file and run `retry`.

## Installing it (once)

On the production server, from the production checkout, with the stack already running (see
[`pre-deploy-checklist.md`](pre-deploy-checklist.md) for a first setup):

1. **Backup key.** On a machine other than the server: `infrastructure/scripts/backup.sh keygen <dir>`. Copy only
   `backup-cert.pem` to the server, as `/srv/local/code/studiohub-backups/backup-cert.pem` (or set `BACKUP_DIR` /
   `BACKUP_CERT` in the state folder's `config`). Keep `backup-private.pem` in the studio's secret store: without it
   no backup can be read.
2. **Install:** `infrastructure/scripts/auto-deploy.sh install`. It records the commit that runs now as deployed,
   writes `~/.local/state/studiohub-deploy/config`, keeps a copy of the script in that folder and adds the cron entry:

   ```
   */2 * * * * ~/.local/state/studiohub-deploy/bin/auto-deploy.sh run > /dev/null 2>> ~/.local/state/studiohub-deploy/cron.log
   ```

   Cron runs that copy, never the checkout's file, which changes as commits are checked out. Each successful deploy
   replaces the copy with the deployed commit's version.
3. Alerts: set `DEPLOY_ALERT_EMAIL` in `config` (see "Alerts by mail") and run `alert-test`.
4. Optional: put a read-only GitHub token in a file and name it as `DEPLOY_GITHUB_TOKEN_FILE` in `config`. Without
   one, GitHub allows 60 API requests an hour per address. The script asks only while a new commit's checks are
   running, about 5 times per push.

The account needs to run `docker` without sudo and to fetch the repository over SSH without a passphrase prompt.

## Rolling back by hand

To go back to an older release: `pause`, check that release out in the production checkout, build it with
`APP_VERSION="$(git describe --tags)"`, run `up -d`, and write its commit to `~/.local/state/studiohub-deploy/deployed`.
Then revert the faulty change on `main`. Once `main`'s tree is good, `resume`. Restoring the database from a backup is
in [`rollback.md`](rollback.md) and `backup.sh restore`.
