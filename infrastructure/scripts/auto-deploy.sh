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
#   auto-deploy.sh backup          take the nightly backup now
#   auto-deploy.sh alert-test      mail a test alert to DEPLOY_ALERT_EMAIL, as a failed deploy would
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
#      version and an operational status;
#   6. where the assistant is switched on (docs/assistant/INSTALL.md), starts it. If it fails, that is logged and mailed
#      (WARN) and StudioHub stays live.
# A failure before step 3 leaves production untouched. A failure after it puts the previous images and commit
# back and restarts them; migrations are not reversed (the backup is named in the log). A failed or held commit
# is not tried again until main moves on or `retry` is run.
#
# Alerts: with DEPLOY_ALERT_EMAIL set, a held, failed or skipped deploy is mailed there with the log lines that
# explain it, through Django's mailer (a one-off container of the django image that runs at the time, so the
# EMAIL_* settings of the environment file apply). A check that cannot be read is mailed once it has failed 5
# passes in a row (10 minutes), once per commit. A mail that cannot be sent is noted in the log; it never stops a
# deploy or a rollback.
#
# Nightly backup (docs/07-deployment/backups.md): the first pass after DEPLOY_BACKUP_AT takes an encrypted backup of
# the database and the uploads, deploys paused or not, and copies it to DEPLOY_BACKUP_COPY_DIR when that is set. One
# that fails is mailed (BACKUP) and tried again every hour. It shares the lock, so it never overlaps a deploy.
#
# State (DEPLOY_STATE_DIR, default ~/.local/state/studiohub-deploy): `config` (read on every start), `deployed`,
# `failed`, `paused`, `deploy.log`, `nightly.log`,
# `nightly-done` and `nightly-tried` (the last nightly backup taken, the last one tried), `last-pass` (time and outcome of the last pass), the lock, and `bin/auto-deploy.sh`, the copy cron runs. The copy is replaced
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
#   DEPLOY_BACKUP_AT           when the nightly backup is due, server time ("01:00"; "off" for none)
#   DEPLOY_BACKUP_KEEP         nightly backups to keep, here and in the copy folder (14)
#   DEPLOY_BACKUP_COPY_DIR     a folder on another disk or server to copy each nightly backup to (none)
#   DEPLOY_BACKUP_MIN_FREE_GB  disk space a backup must leave free; below it the uploads are left out (20)
#   DEPLOY_BACKUP_TIMEOUT      longest a backup, and then its copy, may take, as for timeout(1) ("2h")
#   DEPLOY_ALERT_EMAIL         where alerts go: one address or several, separated by commas (none: no alerts)
#   DEPLOY_ALERT_ON            the events mailed ("HELD FAILED SKIP ERROR WARN BACKUP"); add OK to hear of every deploy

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
ALERT_EMAIL="${DEPLOY_ALERT_EMAIL:-}"
ALERT_ON="${DEPLOY_ALERT_ON:-HELD FAILED SKIP ERROR WARN BACKUP}"
BACKUPS="$(realpath -m "${BACKUP_DIR:-$ROOT/../studiohub-backups}")"
CERT_FILE="${BACKUP_CERT:-$BACKUPS/backup-cert.pem}"
BACKUP_AT="${DEPLOY_BACKUP_AT:-01:00}"
NIGHTLY_KEEP="${DEPLOY_BACKUP_KEEP:-14}"
COPY_DIR="${DEPLOY_BACKUP_COPY_DIR:-}"
MIN_FREE_GB="${DEPLOY_BACKUP_MIN_FREE_GB:-20}"
BACKUP_TIMEOUT="${DEPLOY_BACKUP_TIMEOUT:-2h}"

log() { printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >> "$STATE/deploy.log"; printf '%s\n' "$*"; }
die() { echo "auto-deploy.sh: $*" >&2; exit 1; }

need_root() {
    [ -n "$ROOT" ] && [ -d "$ROOT/.git" ] || die "DEPLOY_ROOT is not set to the production checkout (run install from it)"
    cd "$ROOT"
    COMPOSE=(docker compose -f infrastructure/compose/compose.yml -f infrastructure/compose/compose.prod.yml
             --env-file infrastructure/compose/.env)
    # StudioHub without the optional services (COMPOSE_PROFILES in the env file): what a deploy starts first.
    CORE=(env COMPOSE_PROFILES= "${COMPOSE[@]}")
}

# The images this stack builds (vfx-platform-django, ...), from the compose files of the checked-out commit.
built_images() { "${COMPOSE[@]}" config --images 2>/dev/null | grep -E '^vfx-platform-[a-z0-9-]+$' | sort -u; }

image_id() { docker image inspect -f '{{.Id}}' "$1" 2>/dev/null || true; }

# `docker compose run` of a one-off Django command in the image just built, beside the running stack.
manage() { "${COMPOSE[@]}" run --rm --no-deps -T django python manage.py "$@" < /dev/null; }

# The mail itself, sent by Django in the container (DEFAULT_FROM_EMAIL, the default mailer).
ALERT_PY='
import os
import django
django.setup()
from django.core.mail import send_mail
to = [a.strip() for a in os.environ["ALERT_TO"].replace(";", ",").split(",") if a.strip()]
subject = " ".join(os.environ["ALERT_SUBJECT"].split())[:200]
send_mail(subject, os.environ["ALERT_BODY"], None, to)
print("sent to", ", ".join(to))
'

# alert <event> <sha> <what happened>: mail DEPLOY_ALERT_EMAIL when the event is in DEPLOY_ALERT_ON (TEST always).
# Never fails: a mail that cannot be sent is logged and the pass goes on.
alert() {
    local event="$1" sha="$2" what="$3" body steplog host
    [ -n "$ALERT_EMAIL" ] || return 0
    if [ "$event" != TEST ]; then
        case " $ALERT_ON " in *" $event "*) ;; *) return 0 ;; esac
    fi
    host="$(hostname -f 2>/dev/null || hostname)"
    body="$(
        printf '%s\n\n' "$what"
        printf 'Server:    %s (%s)\n' "$host" "$ROOT"
        printf 'Commit:    %s\n' "$sha"
        printf 'Running:   %s\n' "$(cat "$STATE/deployed" 2>/dev/null || echo '?') ($(git -C "$ROOT" describe --tags 2>/dev/null || echo '?'))"
        printf 'Site says: %s\n\n' "$(curl -sk -m 10 "$SITE_URL/api/v1/info/version/" || echo 'no answer')"
        printf 'On the server: %s/bin/auto-deploy.sh status | retry | resume (docs/07-deployment/auto-deploy.md)\n\n' "$STATE"
        printf -- '--- last entries of %s/deploy.log\n' "$STATE"
        tail -n 25 "$STATE/deploy.log" 2>/dev/null || true
        # The step's own log, when the message names one (check.log, migrate.log, ...).
        steplog="$(grep -o -E "$STATE/[a-z_]+\.log" <<< "$what" | head -1 || true)"
        if [ -n "$steplog" ] && [ -r "$steplog" ]; then
            printf -- '\n--- last lines of %s\n' "$steplog"
            tail -n 40 "$steplog"
        fi
    )"
    # Not through the image's entrypoint, which waits for the database without end: an alert matters most when the
    # database is down. A time limit, so that a mail server that does not answer cannot hold the pass.
    if timeout 120 "${COMPOSE[@]}" run --rm --no-deps -T --entrypoint python \
        -e "ALERT_TO=$ALERT_EMAIL" -e "ALERT_SUBJECT=[StudioHub production] $event ${sha:0:8}: $what" -e "ALERT_BODY=$body" \
        django -c "$ALERT_PY" < /dev/null > "$STATE/alert.log" 2>&1; then
        log "  alert ($event) mailed to $ALERT_EMAIL"
    else
        log "  alert ($event) NOT mailed: see $STATE/alert.log"
    fi
    return 0
}

# error <sha> <message>: logged on every pass; mailed once per commit, when it has lasted 5 passes in a row.
error() {
    local sha="$1" count=1 last="" n=0
    log "ERROR $sha: $2"
    if [ -r "$STATE/errors" ]; then
        read -r last n < "$STATE/errors" || true
        if [ "$last" = "$sha" ]; then
            count=$((n + 1))
        fi
    fi
    echo "$sha $count" > "$STATE/errors"
    if [ "$count" -eq 5 ]; then
        alert ERROR "$sha" "$2 (for 10 minutes)"
    fi
    return 0
}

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

# Wait for the switched stack: Django healthy, no service restarting, the site answering with this version. The
# assistant's services are left out (start_assistant); `ps` lists them even when their profile is off.
wait_healthy() {
    local version="$1" deadline=$((SECONDS + HEALTH_TIMEOUT)) states answer status
    while [ "$SECONDS" -lt "$deadline" ]; do
        states="$("${COMPOSE[@]}" ps --format '{{.Service}} {{.State}} {{.Health}}' 2>/dev/null || true)"
        if grep -q '^django running healthy$' <<< "$states" \
            && ! grep -q -E ' (restarting|exited|dead)| unhealthy$' <<< "$(grep -v -E '^(tls-init|assistant|assistant-model) ' <<< "$states")"; then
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

# The assistant (docs/assistant/INSTALL.md), where it is switched on: after StudioHub, and never a reason to roll StudioHub
# back. A graphics card or a model that is missing is reported, and people work on without it.
start_assistant() {
    local target="$1" version="$2"
    "${COMPOSE[@]}" config --services 2>/dev/null | grep -qx assistant || return 0
    if "${COMPOSE[@]}" up -d --no-build --wait --wait-timeout 180 assistant > "$STATE/assistant.log" 2>&1; then
        log "  the assistant is up"
    else
        log "  the assistant did not start (see $STATE/assistant.log); StudioHub itself is live"
        alert WARN "$target" "$version is live, but the assistant did not start (see $STATE/assistant.log)"
    fi
    return 0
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
    alert HELD "$1" "deploy held, production untouched: $2"
    exit 1
}

deploy() {
    local target="$1" version img id pending pg_old pg_new backup_note=""
    PREV="$(git rev-parse HEAD)"
    if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
        error "$target" "the checkout $ROOT has local changes to tracked files; not deploying"
        exit 1
    fi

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
        [ -r "$CERT_FILE" ] || hold "$target" "$pending migrations to apply and no backup certificate at $CERT_FILE"
        log "  $pending migrations: backing the database up first"
        if ! COMPOSE="${COMPOSE[*]}" BACKUP_CERT="$CERT_FILE" infrastructure/scripts/backup.sh backup --no-media --out "$BACKUPS" \
            > "$STATE/backup.log" 2>&1; then
            hold "$target" "the backup failed (see $STATE/backup.log)"
        fi
        backup_note=" (backup: $(grep -o 'Backup complete: .*' "$STATE/backup.log" | cut -d' ' -f3))"
        log "  backup done$backup_note"
        if ! manage migrate --noinput > "$STATE/migrate.log" 2>&1; then
            log "FAILED $target: migrate failed (see $STATE/migrate.log); the database may be partly migrated$backup_note"
            echo "$target" > "$STATE/failed"
            restore_previous "$PREV"
            alert FAILED "$target" "migrate failed (see $STATE/migrate.log): production still runs $(git describe --tags), on a database that may be partly migrated$backup_note"
            exit 1
        fi
        log "  migrations applied"
    fi

    if ! manage init_platform > "$STATE/init_platform.log" 2>&1; then
        log "  init_platform failed (see $STATE/init_platform.log); continuing, the previous reference data stays"
        alert WARN "$target" "init_platform failed during the deploy of $version (see $STATE/init_platform.log); the deploy goes on with the previous reference data"
    fi

    "${CORE[@]}" up -d --no-build > "$STATE/up.log" 2>&1 || true
    if wait_healthy "$version"; then
        echo "$target" > "$STATE/deployed"
        rm -f "$STATE/failed"
        # The images of the deploy before this one are no longer needed for a rollback.
        while read -r img id; do
            [ -n "$id" ] && [ "$id" != "$(image_id "$img:latest")" ] && docker rmi "$id" > /dev/null 2>&1 || true
        done < "$STATE/previous-images"
        refresh_copy
        log "OK $target ($version) is live$backup_note"
        start_assistant "$target" "$version"
        alert OK "$target" "$version is live$backup_note"
        return 0
    fi

    log "FAILED $target ($version): the new stack did not become healthy; putting $PREV back$backup_note"
    echo "$target" > "$STATE/failed"
    restore_previous "$PREV"
    "${CORE[@]}" up -d --no-build > "$STATE/up.log" 2>&1 || true
    if wait_healthy "$(git describe --tags)"; then
        log "  rolled back: $PREV ($(git describe --tags)) is live again"
        alert FAILED "$target" "$version did not become healthy and was rolled back: $(git describe --tags) is live again$backup_note"
    else
        log "  ROLLBACK DID NOT BECOME HEALTHY: production needs attention"
        alert FAILED "$target" "$version did not become healthy, and the rollback to $(git describe --tags) did not either: PRODUCTION NEEDS ATTENTION$backup_note"
    fi
    exit 1
}

# --- nightly backup ----------------------------------------------------------------------------------------------

mtime() { stat -c %Y "$1" 2>/dev/null || echo 0; }

# Due when none was taken since the last DEPLOY_BACKUP_AT, and none was tried in the last hour.
nightly_due() {
    local now at
    [ "$BACKUP_AT" != off ] || return 1
    now="$(date +%s)"
    if ! at="$(date -d "today $BACKUP_AT" +%s 2>/dev/null)"; then
        at=0  # unreadable: say so through nightly()
    fi
    [ "$now" -ge "$at" ] || at="$(date -d "yesterday $BACKUP_AT" +%s)"
    [ "$at" -eq 0 ] || [ "$(mtime "$STATE/nightly-done")" -lt "$at" ] || return 1
    [ $((now - $(mtime "$STATE/nightly-tried"))) -ge 3600 ]
}

# nightly_problem <what>: logged every time; mailed once a day, however often the backup is tried again.
nightly_problem() {
    log "BACKUP $1"
    if [ $(($(date +%s) - $(mtime "$STATE/nightly-alerted"))) -ge 72000 ]; then
        touch "$STATE/nightly-alerted"
        alert BACKUP "$(git rev-parse HEAD)" "$1"
    fi
}

run_backup_sh() {  # its output goes to nightly.log
    COMPOSE="${COMPOSE[*]}" BACKUP_CERT="$CERT_FILE" BACKUP_KEEP="$NIGHTLY_KEEP" \
        timeout -k 60 "$BACKUP_TIMEOUT" infrastructure/scripts/backup.sh "$@" < /dev/null >> "$STATE/nightly.log" 2>&1
}

# Space the uploads need, in KB (0 when it cannot be read: the backup then says what is wrong).
media_kb() { "${COMPOSE[@]}" exec -T django du -sk /app/media < /dev/null 2>/dev/null | cut -f1 | grep -E '^[0-9]+$' || echo 0; }

# Take the nightly backup. Returns 1 when there is none, or the uploads or the copy are missing from it. A database
# backup that worked counts as done: the rest is reported, and tried again the next night.
nightly() {
    local dir="$BACKUPS/nightly" free need args=() made problem=""
    touch "$STATE/nightly-tried"
    : > "$STATE/nightly.log"
    if ! date -d "today $BACKUP_AT" > /dev/null 2>&1 && [ "$BACKUP_AT" != off ]; then
        nightly_problem "no nightly backup: DEPLOY_BACKUP_AT is '$BACKUP_AT', not a time like 01:00"
        return 1
    fi
    if [ ! -r "$CERT_FILE" ]; then
        nightly_problem "no nightly backup: there is no backup certificate at $CERT_FILE"
        return 1
    fi
    (umask 077; mkdir -p "$dir")

    free="$(df -Pk "$dir" | awk 'NR == 2 {print $4}')"
    need="$(media_kb)"
    if [ $((free - need)) -lt $((MIN_FREE_GB * 1024 * 1024)) ]; then
        args=(--no-media)
        problem="the uploads ($((need / 1024)) MB) were left out: $((free / 1024)) MB are free and $MIN_FREE_GB GB must stay free"
    fi

    if ! run_backup_sh backup --out "$dir" "${args[@]}"; then
        nightly_problem "the nightly backup failed (see $STATE/nightly.log); it is tried again every hour"
        return 1
    fi
    made="$(grep -o '^Backup complete: .*' "$STATE/nightly.log" | tail -1 | cut -d' ' -f3-)"
    echo "$made" > "$STATE/nightly-done"
    log "BACKUP $made ($(du -sh "$made" | cut -f1))"

    if [ -n "$COPY_DIR" ] && ! run_backup_sh copy "$made" "$COPY_DIR"; then
        problem="${problem:+$problem; and }it could not be copied to $COPY_DIR (see $STATE/nightly.log)"
    fi
    if [ -n "$problem" ]; then
        nightly_problem "a nightly backup was taken, but $problem"
        return 1
    fi
    rm -f "$STATE/nightly-alerted"
    return 0
}

# The time and outcome of the last pass, in last-pass (overwritten, so it does not grow): a quiet pass writes nothing
# to deploy.log, and cron.log only gets errors, so this is what shows that cron runs. `status` prints it.
PASS_RESULT=""
note_pass() {
    local rc=$?
    [ "$rc" -eq 0 ] || PASS_RESULT="${PASS_RESULT:-stopped}: ended with exit $rc (see deploy.log, cron.log)"
    printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$PASS_RESULT" > "$STATE/last-pass"
}

cmd_run() {
    need_root
    exec 9> "$STATE/lock"
    flock -n 9 || exit 0
    trap note_pass EXIT
    if nightly_due; then
        PASS_RESULT="taking the nightly backup"
        nightly || true
    fi
    PASS_RESULT="paused: $(cat "$STATE/paused" 2>/dev/null || true)"
    [ ! -e "$STATE/paused" ] || exit 0

    local target deployed state
    PASS_RESULT="could not reach origin (git ls-remote)"
    target="$(timeout 60 git ls-remote origin "refs/heads/$BRANCH" | cut -f1)" || exit 0
    PASS_RESULT="no branch $BRANCH on origin"
    [ -n "$target" ] || exit 0
    deployed="$(cat "$STATE/deployed" 2>/dev/null || git rev-parse HEAD)"
    PASS_RESULT="up to date: $BRANCH is ${target:0:8}, deployed"
    [ "$target" != "$deployed" ] || exit 0
    PASS_RESULT="$BRANCH ${target:0:8} was skipped (failed, held or red checks): waiting for a new commit or retry"
    [ "$target" != "$(cat "$STATE/failed" 2>/dev/null || true)" ] || exit 0

    PASS_RESULT="reading the checks of ${target:0:8}"
    state="$(checks_state "$target")"
    case "$state" in
        red:* | green | wait) rm -f "$STATE/errors" ;;
    esac
    case "$state" in
        green)
            PASS_RESULT="deploying ${target:0:8}"
            deploy "$target"
            PASS_RESULT="deployed ${target:0:8}" ;;
        wait)
            PASS_RESULT="waiting for the checks of ${target:0:8}"
            if [ "$(cat "$STATE/waiting" 2>/dev/null || true)" != "$target" ]; then
                echo "$target" > "$STATE/waiting"
                log "WAIT $target: checks not finished yet"
            fi ;;
        red:*)
            PASS_RESULT="skipped ${target:0:8}: checks did not pass"
            echo "$target" > "$STATE/failed"
            log "SKIP $target: checks did not pass (${state#red:})"
            alert SKIP "$target" "not deployed: GitHub's checks did not pass (${state#red:}); production keeps $(cat "$STATE/deployed" 2>/dev/null || echo '?')" ;;
        *)
            PASS_RESULT="could not read the checks of ${target:0:8}"
            error "$target" "could not read the checks (${state:-no answer})" ;;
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
    if [ -r "$STATE/last-pass" ]; then
        local age=$(( $(date +%s) - $(stat -c %Y "$STATE/last-pass") ))
        echo "last pass: $(cat "$STATE/last-pass") ($((age / 60)) min ago)"
        if ! flock -n "$STATE/lock" true; then
            echo "           a pass is running now (a deploy takes a few minutes)"
        elif [ "$age" -ge 300 ]; then
            echo "           no pass for over 5 minutes: is cron running? (crontab -l, cron.log)"
        fi
    else
        echo "last pass: none recorded yet"
    fi
    if [ "$BACKUP_AT" = off ]; then
        echo "backup:    off (DEPLOY_BACKUP_AT)"
    elif [ -r "$STATE/nightly-done" ]; then
        echo "backup:    $(cat "$STATE/nightly-done") ($((($(date +%s) - $(mtime "$STATE/nightly-done")) / 3600)) h ago; every night at $BACKUP_AT$([ -z "$COPY_DIR" ] || echo ", copied to $COPY_DIR"))"
    else
        echo "backup:    none taken yet (every night at $BACKUP_AT)"
    fi
    [ -n "$COPY_DIR" ] || echo "           not copied to another disk (DEPLOY_BACKUP_COPY_DIR is not set)"
    [ -e "$STATE/nightly-alerted" ] && echo "           PROBLEM: $(grep ' BACKUP ' "$STATE/deploy.log" | tail -1)"
    [ -e "$STATE/failed" ] && echo "skipped:   $(cat "$STATE/failed") (failed, held or red checks; 'retry' to try it again)"
    [ -e "$STATE/paused" ] && echo "PAUSED:    $(cat "$STATE/paused")"
    if [ -n "$ALERT_EMAIL" ]; then
        echo "alerts:    $ALERT_EMAIL on $ALERT_ON"
    else
        echo "alerts:    off (DEPLOY_ALERT_EMAIL is not set)"
    fi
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
    backup)
        need_root
        exec 9> "$STATE/lock"
        flock -w 600 9 || die "another pass has held the lock for 10 minutes"
        nightly || die "see $STATE/nightly.log" ;;
    alert-test)
        need_root
        [ -n "$ALERT_EMAIL" ] || die "DEPLOY_ALERT_EMAIL is not set (state folder's config)"
        alert TEST "$(git rev-parse HEAD)" "a test of the deploy alerts, sent by hand; nothing happened to production"
        tail -n 1 "$STATE/deploy.log" ;;
    checks)
        need_root
        sha="${2:-$(timeout 60 git ls-remote origin "refs/heads/$BRANCH" | cut -f1)}"
        echo "$sha $(checks_state "$sha")" ;;
    *) sed -n '3,17p' "$0"; exit 2 ;;
esac
