# ADR-0044: Production deploys itself from main, pulled by the server

Status: **accepted** (2026-12-14, the owner: "when it pushes to main CI should deploy on the production server, no manual
deployment"; chose the server pulling over a self-hosted runner, and a backup before every migration) · Script:
`infrastructure/scripts/auto-deploy.sh` · Operating it: [`docs/07-deployment/auto-deploy.md`](../07-deployment/auto-deploy.md)

## Context

Production is one compose stack on a server on the studio's private network (192.168.1.238). GitHub's hosted runners
cannot reach it. Until now a release was deployed by hand: check out the tag, build, migrate, restart (4.50.0 and 4.50.1
on 2026-12-14). The owner wants a push to `main` to reach production with no step by hand.

## Decisions

1. **The server pulls.** A cron entry on the production server runs `auto-deploy.sh run` every 2 minutes. It reads
   `main`'s newest commit with `git ls-remote` and does nothing more unless that commit differs from the deployed
   one. Nothing on the server is reachable from GitHub, and the server holds no credential that can change GitHub.
   **Not chosen:** a self-hosted Actions runner on the server. The repository is public, and GitHub advises against
   self-hosted runners there: a workflow from a pull request can be pointed at that machine. A personal repository
   also cannot restrict a runner to chosen workflows.
2. **Only a green commit, and only the newest one.** The deploy waits until GitHub reports CI passed for the commit,
   and Containers passed when Containers ran for it (it runs only for infrastructure and lock-file changes). A red
   commit is skipped. Several pushes in a row deploy only the last.
3. **Nothing changes in production until the new release has been checked.** Images are built first. `check --deploy`
   then runs in the new image, so a release that needs a new setting stops before the switch. A change of PostgreSQL
   major version holds the deploy, because that upgrade needs the dump and restore procedure.
4. **A backup before any migration, or no migration.** When the new code has unapplied migrations, an encrypted database
   backup (`backup.sh`, CMS to a public certificate) is taken first. No certificate or a failed backup holds the deploy.
   `init_platform` runs on every deploy, since it is idempotent and every release that seeds codes asks for it.
5. **Health decides, and a failure puts the previous release back.** After the switch, Django must be healthy, no
   service may be restarting, and the site must answer `/api/v1/info/version/` with the new version and
   `/api/v1/info/status/` with `operational` within 5 minutes. Otherwise the previous images, which are kept until
   the next successful deploy, and the previous commit are put back and restarted. Migrations are not reversed; the
   log names the backup.
6. **A failed or held commit is not retried on its own**, so a broken release cannot loop. The next push to `main`,
   or `auto-deploy.sh retry`, tries again. `pause` stops deploys, for a release whose checklist entry needs a step by
   hand (a new setting in the environment file, an audit before a migration).

## Consequences

- Merging to `main` is deploying. A commit reaches production about 10 minutes after the push: CI's run plus up to
  2 minutes. Release tags still name what was shipped, but production no longer waits for one. Between tags, the
  sign-in page shows `git describe` output such as `v4.50.1-3-gabc1234`.
- The deployed image is the one built on the server, from the commit CI tested, not CI's own artifact.
- A release whose checklist entry needs a step by hand must have that step done before it reaches `main`, or deploys
  must be paused first.
- The record of deploys is the server's log (`~/.local/state/studiohub-deploy/deploy.log`), not the Actions tab.
  A held, failed or skipped deploy is also mailed to `DEPLOY_ALERT_EMAIL`, through Django's mailer in a one-off
  container of the image that runs, so no second set of mail settings exists (amended 2026-12-14).
- Rolling back after a migration brings back the old code on the new schema. That is safe while migrations stay
  additive, as the project's migrations have been. Otherwise restore the backup.
