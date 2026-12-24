# Automatic deploys to the dev stack

A push to `develop` deploys itself to the dev stack (`http://localhost` on the development machine, the stack of
[`make up`](local-development.md)) once CI has passed for it, as a push to `main` deploys production
([`auto-deploy.md`](auto-deploy.md)). Everything is done by `infrastructure/scripts/dev-auto-deploy.sh`, run from cron
every 2 minutes. Asked for by the owner on 2026-12-24.

## What happens after a push to `develop`

1. Within 2 minutes the machine sees that `develop` has moved. It waits until GitHub reports **CI** passed for that
   commit, and **Containers** too when it ran for it. A red commit is skipped (`SKIP` in the log).
2. It checks the commit out in the **deploy checkout**, `../studiohub-dev` beside the developer checkout (a git
   worktree nobody works in), and copies `backend/.env.local` into it from the developer checkout.
3. It builds the images of `django`, `celery`, `celery-media`, `celery-beat` and `nginx`, and the assistant's when
   the assistant runs and `assistant/` changed, with `APP_VERSION` from `git describe --tags`.
4. It recreates those containers. Django applies the commit's migrations to the **live development database** as
   it starts, as `make up` does. No backup is taken first.
5. It reloads nginx and waits up to 5 minutes for the site to answer with the new version and an operational
   status. If it doesn't, it puts the previous images and commit back and restarts them (`FAILED` and `rolled
   back` in the log). Migrations are not reversed.

About 10 minutes pass from the push to the new version on the sign-in page, most of it CI. A failed or skipped
commit is not tried again until the next push to `develop`, or `retry`.

## The deploy checkout and the developer checkout

The dev stack runs the code of the checkout it is started from: `django` mounts its `backend/`. Before this, that
was the developer checkout, so switching branches there changed what dev ran. Now the stack runs from
`../studiohub-dev`, which only the script moves. What git does not hold stays in the developer checkout:

- `backend/.env.local`: copied into the deploy checkout at every deploy. After changing it, run `retry`.
- `backend/media` (uploads): mounted into the containers from the developer checkout by `compose.media.yml` in the
  state folder. A symbolic link would not work: it would point at a path the containers do not have.

`make up` in the developer checkout still works and takes the stack back to that checkout (same project,
`vfx-platform`), for example to try a branch on dev by hand. `pause` first, or the next push to `develop` takes it
back. When done, `resume` and `retry`.

## Day to day

```bash
S=~/.local/state/studiohub-dev-deploy/bin/dev-auto-deploy.sh
$S status          # what is deployed, what the site says, where the stack runs from, the last pass and log lines
$S checks          # what GitHub's checks say for develop's newest commit: green, wait or red
$S pause "reason"  # stop deploying, e.g. while trying a branch on dev with make up
$S resume
$S retry           # deploy develop's newest commit on the next pass, even when it is deployed or was skipped
```

The log is `~/.local/state/studiohub-dev-deploy/deploy.log` (`WAIT`, `DEPLOY`, `OK`, `SKIP`, `FAILED`, `ERROR`,
`PAUSED`, ...); a pass that finds nothing new writes nothing there. `build.log` and `up.log` beside it hold the last
deploy's output, and `last-pass` the time and outcome of the last pass. `cron.log` gets only error output.

## GitHub's API

The checks are read from GitHub's API with the token of `gh` when it is signed in (`gh auth token`), or with a
read-only token named as `DEV_DEPLOY_GITHUB_TOKEN_FILE` in the state folder's `config`. Without either, GitHub allows
60 requests an hour per address, shared with the production server when both leave by the same address. The script
asks only while a new commit's checks are running.

## Installing it (once)

From the developer checkout, with the dev stack running:

```bash
infrastructure/scripts/dev-auto-deploy.sh install
```

It makes `../studiohub-dev` (a detached worktree at `origin/develop`), writes `~/.local/state/studiohub-dev-deploy/config`
(`DEV_DEPLOY_ROOT`, `DEV_DEPLOY_SOURCE`), keeps a copy of the script there and adds the cron entry:

```
*/2 * * * * ~/.local/state/studiohub-dev-deploy/bin/dev-auto-deploy.sh run > /dev/null 2>> ~/.local/state/studiohub-dev-deploy/cron.log
```

Cron runs that copy, never the checkout's file; each successful deploy replaces it with the deployed commit's
version. Nothing is recorded as deployed, so the first pass moves the stack onto the deploy checkout. The account
needs to run `docker` without sudo and to fetch the repository over SSH without a passphrase prompt.
`uninstall` removes the cron entry and keeps the deploy checkout and the state folder.
