#!/usr/bin/env bash
#
# Pull-based continuous deployment of the production compose stack (ADR-0044).
#
#   auto-deploy.sh install         once, from the production checkout: keep a copy of this script in the state
#                                  folder, record the commit that runs now, and add the cron entry (every 2 minutes)
#   auto-deploy.sh run             one pass, as cron runs it: deploy the newest commit of main once its checks passed
#   auto-deploy.sh status          what is deployed, what was tried last, whether deploys are paused
#   auto-deploy.sh pause [REASON]  stop deploying, e.g. before a release that needs a step by hand
#   auto-deploy.sh resume          deploy again
#   auto-deploy.sh retry           try again a commit whose deploy failed or was held (it is skipped otherwise)
#   auto-deploy.sh checks [SHA]    what GitHub's checks say for a commit (default: the newest of main): green,
#                                  wait or red, as a pass would read them
#   auto-deploy.sh uninstall       remove the cron entry (the state folder is kept)
#
# A pass does nothing unless main has moved past the deployed commit. It deploys the newest commit of main only,
# and only once GitHub reports CI passed for it and Containers passed when Containers ran for it. A deploy:
#   1. checks the commit out (detached) and builds every image with APP_VERSION from `git describe --tags`;
#   2. before touching the running stack: `check --deploy` must pass in the new image, and a change of PostgreSQL
#      major version holds the deploy (that upgrade is a manual procedure, pre-deploy-checklist.md);
#   3. when the new code has unapplied migrations: an encrypted database backup (backup.sh) first, then `migrate`;
#      no backup, no migration, no deploy;
#   4. `init_platform` (idempotent: adds the codes and grants the release defines);
#   5. recreates the changed containers and waits until Django is healthy and the site answers with the new
#      version and an operational status.
# A failure before step 3 leaves production untouched. A failure after it puts the previous images and commit
# back and restarts them; migrations are not reversed (the backup is named in the log). A failed or held commit
# is not tried again until main moves on or `retry` is run.
#
# State (DEPLOY_STATE_DIR, default ~/.local/state/studiohub-deploy): `config` (read on every start), `deployed`,
# `failed`, `paused`, `deploy.log`, the lock, and `bin/auto-deploy.sh`, the copy cron runs. The copy is replaced
# (atomically) from the checkout after each deploy, so a change to this script takes effect from the next pass.
#
# config, or the environment:
#   DEPLOY_ROOT                the production checkout (required; written by install)
#   DEPLOY_BRANCH              the branch followed (main)
#   DEPLOY_GITHUB_REPO         owner/name on GitHub (read from the origin URL)
#   DEPLOY_GITHUB_TOKEN_FILE   a file holding a read-only token for the GitHub API (optional; without one the
#                              office shares GitHub's 60 requests an hour per address)
#   DEPLOY_REQUIRED_CHECKS     workflows that must pass ("CI")
#   DEPLOY_IF_RUN_CHECKS       workflows that must pass when they ran for the commit ("Containers")
#   DEPLOY_HEALTH_TIMEOUT      seconds to wait for the new stack (300)
#   DEPLOY_SITE_URL            address checked after the switch (https://localhost)
#   BACKUP_DIR                 where pre-migration backups go (<checkout>/../studiohub-backups)
#   BACKUP_CERT                the backup certificate (BACKUP_DIR/backup-cert.pem)

set -euo pipefail
export PATH="/usr/local/bin:/usr/bin:/bin:${PATH:-}"

STATE="${DEPLOY_STATE_DIR:-$HOME/.local/state/studiohub-deploy}"
mkdir -p "$STATE"
chmod 700 "$STATE"
# shellcheck disable=SC1091
[ -r "$STATE/config" ] && . "$STATE/config"

ROOT="${DEPLOY_ROOT:-}"
BRANCH="${DEPLOY_BRANCH:-main}"
REQUIRED_CHECKS="${DEPLOY_REQUIRED_CHECKS:-CI}"
IF_RUN_CHECKS="${DEPLOY_IF_RUN_CHECKS:-Containers}"
HEALTH_TIMEOUT="${DEPLOY_HEALTH_TIMEOUT:-300}"
SITE_URL="${DEPLOY_SITE_URL:-https://localhost}"

log() { printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >> "$STATE/deploy.log"; printf '%s\n' "$*"; }
die() { echo "auto-deploy.sh: $*" >&2; exit 1; }

need_root() {
    [ -n "$ROOT" ] && [ -d "$ROOT/.git" ] || die "DEPLOY_ROOT is not set to the production checkout (run install from it)"
    cd "$ROOT"
    COMPOSE=(docker compose -f infrastructure/compose/compose.yml -f infrastructure/compose/compose.prod.yml
             --env-file infrastructure/compose/.env)
}

# The images this stack builds (vfx-platform-django, ...), from the compose files of the checked-out commit.
built_images() { "${COMPOSE[@]}" config --images 2>/dev/null | grep -E '^vfx-platform-[a-z0-9-]+$' | sort -u; }

image_id() { docker image inspect -f '{{.Id}}' "$1" 2>/dev/null || true; }

# `docker compose run` of a one-off Django command in the image just built, beside the running stack.
manage() { "${COMPOSE[@]}" run --rm --no-deps -T django python manage.py "$@" < /dev/null; }

github_repo() {
    if [ -n "${DEPLOY_GITHUB_REPO:-}" ]; then echo "$DEPLOY_GITHUB_REPO"; return; fi
    git -C "$ROOT" remote get-url origin | sed -E 's#^(git@github\.com:|https://github\.com/)##; s#\.git$##'
}

# green | wait | red:<workflow>=<conclusion>,...  for the push runs of one commit.
checks_state() {
    local sha="$1" token="" json
    if [ -n "${DEPLOY_GITHUB_TOKEN_FILE:-}" ] && [ -r "$DEPLOY_GITHUB_TOKEN_FILE" ]; then
        token="$(tr -d '[:space:]' < "$DEPLOY_GITHUB_TOKEN_FILE")"
    fi
    local args=(-fsS -m 20 -H "Accept: application/vnd.github+json")
    [ -n "$token" ] && args+=(-H "Authorization: Bearer $token")
    json="$(curl "${args[@]}" "https://api.github.com/repos/$(github_repo)/actions/runs?head_sha=$sha&event=push&per_page=100")" \
        || { echo "wait"; return; }
    REQUIRED="$REQUIRED_CHECKS" IF_RUN="$IF_RUN_CHECKS" python3 -c '
import json, os, sys
runs = json.load(sys.stdin).get("workflow_runs", [])
latest = {}
for run in runs:
    name = run.get("name")
    if name not in latest or run.get("created_at", "") > latest[name].get("created_at", ""):
        latest[name] = run
required = os.environ["REQUIRED"].split()
if_run = os.environ["IF_RUN"].split()
red, waiting = [], False
for name in required + if_run:
    run = latest.get(name)
    if run is None:
        # A required workflow may not be registered yet; one that runs only for some paths may never be.
        waiting = waiting or name in required
        continue
    if run.get("status") != "completed":
        waiting = True
    elif run.get("conclusion") != "success":
        red.append("%s=%s" % (name, run.get("conclusion")))
print("red:" + ",".join(red) if red else ("wait" if waiting else "green"))
' <<< "$json"
}

# Wait for the switched stack: Django healthy, no service restarting, the site answering with this version.
wait_healthy() {
    local version="$1" deadline=$((SECONDS + HEALTH_TIMEOUT)) states answer status
    while [ "$SECONDS" -lt "$deadline" ]; do
        states="$("${COMPOSE[@]}" ps --format '{{.Service}} {{.State}} {{.Health}}' 2>/dev/null || true)"
        if grep -q '^django running healthy$' <<< "$states" \
            && ! grep -q -E ' (restarting|exited|dead)| unhealthy$' <<< "$(grep -v '^tls-init ' <<< "$states")"; then
            answer="$(curl -sk -m 10 "$SITE_URL/api/v1/info/version/" || true)"
            status="$(curl -sk -m 10 "$SITE_URL/api/v1/info/status/" || true)"
            if grep -q "\"version\":\"$version\"" <<< "$answer" && grep -q '"status":"operational"' <<< "$status"; then
                return 0
            fi
        fi
        sleep 5
    done
    log "  not healthy after ${HEALTH_TIMEOUT}s: $(tr '\n' ';' <<< "${states:-}") version answer: ${answer:-none}"
    return 1
}

# Point every built image back at what ran before the deploy, and the checkout at its commit.
restore_previous() {
    local prev="$1" img id
    while read -r img id; do
        [ -n "$id" ] && docker tag "$id" "$img:latest"
    done < "$STATE/previous-images"
    git checkout -q --detach "$prev"
}

refresh_copy() {
    mkdir -p "$STATE/bin"
    cp "$ROOT/infrastructure/scripts/auto-deploy.sh" "$STATE/bin/.auto-deploy.sh.new"
    chmod 700 "$STATE/bin/.auto-deploy.sh.new"
    mv -f "$STATE/bin/.auto-deploy.sh.new" "$STATE/bin/auto-deploy.sh"
}

hold() {  # hold <sha> <reason>: production untouched, the commit is not tried again
    log "HELD $1: $2"
    echo "$1" > "$STATE/failed"
    restore_previous "$PREV"
    exit 1
}

deploy() {
    local target="$1" version img id pending pg_old pg_new backup_note=""
    PREV="$(git rev-parse HEAD)"
    [ -z "$(git status --porcelain --untracked-files=no)" ] || die "the checkout has local changes to tracked files; not deploying"

    git fetch -q --tags origin
    git checkout -q --detach "$target"
    version="$(git describe --tags)"
    log "DEPLOY $target ($version), replacing $PREV"

    : > "$STATE/previous-images"
    for img in $(built_images); do
        echo "$img $(image_id "$img:latest")" >> "$STATE/previous-images"
    done

    if ! APP_VERSION="$version" "${COMPOSE[@]}" build > "$STATE/build.log" 2>&1; then
        hold "$target" "the build failed (tail of $STATE/build.log: $(tail -3 "$STATE/build.log" | tr '\n' ' '))"
    fi

    pg_old="$(docker image inspect -f '{{range .Config.Env}}{{println .}}{{end}}' \
        "$(awk '$1 == "vfx-platform-postgres" {print $2}' "$STATE/previous-images")" 2>/dev/null | grep '^PG_MAJOR=' || true)"
    pg_new="$(docker image inspect -f '{{range .Config.Env}}{{println .}}{{end}}' vfx-platform-postgres:latest 2>/dev/null \
        | grep '^PG_MAJOR=' || true)"
    if [ -n "$pg_old" ] && [ "$pg_old" != "$pg_new" ]; then
        hold "$target" "PostgreSQL moves from ${pg_old#PG_MAJOR=} to ${pg_new#PG_MAJOR=}: follow the upgrade in pre-deploy-checklist.md by hand"
    fi

    if ! manage check --deploy --fail-level ERROR > "$STATE/check.log" 2>&1; then
        hold "$target" "check --deploy failed in the new image (see $STATE/check.log): the environment file probably needs a new setting"
    fi

    local plan
    if ! plan="$(manage showmigrations --plan 2> "$STATE/showmigrations.log")"; then
        hold "$target" "could not list the migrations (see $STATE/showmigrations.log)"
    fi
    pending="$(grep -c '^\[ \]' <<< "$plan" || true)"
    if [ "${pending:-0}" -gt 0 ]; then
        local backup_dir="${BACKUP_DIR:-$ROOT/../studiohub-backups}"
        local cert="${BACKUP_CERT:-$backup_dir/backup-cert.pem}"
        [ -r "$cert" ] || hold "$target" "$pending migrations to apply and no backup certificate at $cert"
        log "  $pending migrations: backing the database up first"
        if ! COMPOSE="${COMPOSE[*]}" BACKUP_CERT="$cert" infrastructure/scripts/backup.sh backup --no-media --out "$backup_dir" \
            > "$STATE/backup.log" 2>&1; then
            hold "$target" "the backup failed (see $STATE/backup.log)"
        fi
        backup_note=" (backup: $(grep -o 'Backup complete: .*' "$STATE/backup.log" | cut -d' ' -f3))"
        log "  backup done$backup_note"
        if ! manage migrate --noinput > "$STATE/migrate.log" 2>&1; then
            log "FAILED $target: migrate failed (see $STATE/migrate.log); the database may be partly migrated$backup_note"
            echo "$target" > "$STATE/failed"
            restore_previous "$PREV"
            exit 1
        fi
        log "  migrations applied"
    fi

    if ! manage init_platform > "$STATE/init_platform.log" 2>&1; then
        log "  init_platform failed (see $STATE/init_platform.log); continuing, the previous reference data stays"
    fi

    "${COMPOSE[@]}" up -d --no-build > "$STATE/up.log" 2>&1 || true
    if wait_healthy "$version"; then
        echo "$target" > "$STATE/deployed"
        rm -f "$STATE/failed"
        # The images of the deploy before this one are no longer needed for a rollback.
        while read -r img id; do
            [ -n "$id" ] && [ "$id" != "$(image_id "$img:latest")" ] && docker rmi "$id" > /dev/null 2>&1 || true
        done < "$STATE/previous-images"
        refresh_copy
        log "OK $target ($version) is live$backup_note"
        return 0
    fi

    log "FAILED $target ($version): the new stack did not become healthy; putting $PREV back$backup_note"
    echo "$target" > "$STATE/failed"
    restore_previous "$PREV"
    "${COMPOSE[@]}" up -d --no-build > "$STATE/up.log" 2>&1 || true
    if wait_healthy "$(git describe --tags)"; then
        log "  rolled back: $PREV ($(git describe --tags)) is live again"
    else
        log "  ROLLBACK DID NOT BECOME HEALTHY: production needs attention"
    fi
    exit 1
}

cmd_run() {
    need_root
    exec 9> "$STATE/lock"
    flock -n 9 || exit 0
    [ ! -e "$STATE/paused" ] || exit 0

    local target deployed state
    target="$(timeout 60 git ls-remote origin "refs/heads/$BRANCH" | cut -f1)" || exit 0
    [ -n "$target" ] || exit 0
    deployed="$(cat "$STATE/deployed" 2>/dev/null || git rev-parse HEAD)"
    [ "$target" != "$deployed" ] || exit 0
    [ "$target" != "$(cat "$STATE/failed" 2>/dev/null || true)" ] || exit 0

    state="$(checks_state "$target")"
    case "$state" in
        green) deploy "$target" ;;
        wait)
            if [ "$(cat "$STATE/waiting" 2>/dev/null || true)" != "$target" ]; then
                echo "$target" > "$STATE/waiting"
                log "WAIT $target: checks not finished yet"
            fi ;;
        red:*)
            echo "$target" > "$STATE/failed"
            log "SKIP $target: checks did not pass (${state#red:})" ;;
        *) log "ERROR $target: could not read the checks (${state:-no answer})" ;;
    esac
}

cmd_status() {
    local deployed
    deployed="$(cat "$STATE/deployed" 2>/dev/null || echo none)"
    echo "checkout:  ${ROOT:-not installed}"
    if [ -n "$ROOT" ] && [ "$deployed" != none ]; then
        echo "deployed:  $deployed ($(git -C "$ROOT" describe --tags "$deployed" 2>/dev/null || echo '?'))"
    else
        echo "deployed:  $deployed"
    fi
    echo "site says: $(curl -sk -m 10 "$SITE_URL/api/v1/info/version/" || echo 'no answer')"
    [ -e "$STATE/failed" ] && echo "skipped:   $(cat "$STATE/failed") (failed, held or red checks; 'retry' to try it again)"
    [ -e "$STATE/paused" ] && echo "PAUSED:    $(cat "$STATE/paused")"
    echo "cron:      $(crontab -l 2>/dev/null | grep -F "$STATE/bin/auto-deploy.sh" || echo 'not installed')"
    echo "--- last entries of $STATE/deploy.log"
    tail -n 15 "$STATE/deploy.log" 2>/dev/null || true
}

cmd_install() {
    ROOT="${DEPLOY_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
    need_root
    [ -r infrastructure/compose/.env ] || die "$ROOT/infrastructure/compose/.env is missing"
    if [ ! -e "$STATE/config" ]; then
        (umask 077; printf 'DEPLOY_ROOT=%q\n' "$ROOT" > "$STATE/config")
    fi
    [ -e "$STATE/deployed" ] || git rev-parse HEAD > "$STATE/deployed"
    mkdir -p "$STATE/bin"
    cp "${BASH_SOURCE[0]}" "$STATE/bin/auto-deploy.sh"
    chmod 700 "$STATE/bin/auto-deploy.sh"
    local line="*/2 * * * * $STATE/bin/auto-deploy.sh run > /dev/null 2>> $STATE/cron.log"
    if ! crontab -l 2>/dev/null | grep -qF "$STATE/bin/auto-deploy.sh run"; then
        { crontab -l 2>/dev/null || true; echo "$line"; } | crontab -
    fi
    log "INSTALLED for $ROOT; deployed = $(cat "$STATE/deployed")"
    cmd_status
}

cmd_uninstall() {
    crontab -l 2>/dev/null | grep -vF "$STATE/bin/auto-deploy.sh run" | crontab -
    log "UNINSTALLED (cron entry removed)"
}

case "${1:-}" in
    install) cmd_install ;;
    run) cmd_run ;;
    status) cmd_status ;;
    pause) shift; echo "${*:-paused by hand} ($(date -u +%Y-%m-%dT%H:%M:%SZ))" > "$STATE/paused"; log "PAUSED: $(cat "$STATE/paused")" ;;
    resume) rm -f "$STATE/paused"; log "RESUMED" ;;
    retry) rm -f "$STATE/failed" "$STATE/waiting"; log "RETRY: the skipped commit will be tried on the next pass" ;;
    uninstall) cmd_uninstall ;;
    checks)
        need_root
        sha="${2:-$(timeout 60 git ls-remote origin "refs/heads/$BRANCH" | cut -f1)}"
        echo "$sha $(checks_state "$sha")" ;;
    *) sed -n '3,15p' "$0"; exit 2 ;;
esac
