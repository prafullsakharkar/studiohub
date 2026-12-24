#!/usr/bin/env bash
#
# Pull-based deploys of the development stack from develop, as auto-deploy.sh does for production from main
# (docs/07-deployment/dev-auto-deploy.md).
#
#   dev-auto-deploy.sh install         once, from a developer checkout: make the deploy checkout (a worktree beside
#                                      it), keep a copy of this script in the state folder and add the cron entry
#                                      (every 2 minutes); the first pass moves the dev stack onto the deploy checkout
#   dev-auto-deploy.sh run             one pass, as cron runs it: deploy develop's newest commit once its checks passed
#   dev-auto-deploy.sh status          what is deployed, what the site says, the last pass
#   dev-auto-deploy.sh pause [REASON]  stop deploying, e.g. while testing a branch on the dev stack by hand
#   dev-auto-deploy.sh resume          deploy again
#   dev-auto-deploy.sh retry           deploy develop's newest commit on the next pass, even if it is deployed,
#                                      failed or skipped (also after a change to backend/.env.local, or `make up`)
#   dev-auto-deploy.sh checks [SHA]    what GitHub's checks say for a commit (default: develop's newest)
#   dev-auto-deploy.sh uninstall       remove the cron entry (the state folder and the deploy checkout are kept)
#
# A pass does nothing unless develop has moved past the deployed commit, and deploys only once GitHub reports CI
# passed for it (and Containers, when Containers ran for it). A deploy:
#   1. checks the commit out (detached) in the deploy checkout, which nobody works in, and copies
#      backend/.env.local from the developer checkout into it;
#   2. builds the images of django, celery, celery-media, celery-beat and nginx (and the assistant's, when the
#      assistant runs and assistant/ changed) with APP_VERSION from `git describe --tags`;
#   3. recreates those containers; Django applies the new migrations to the development database as it starts
#      (compose.dev.yml); no backup is taken first, as with `make up`;
#   4. reloads nginx and waits until the site answers with the new version and an operational status.
# If the stack does not become healthy, the previous images and commit are put back and restarted (migrations
# are not reversed). A failed or skipped commit is not tried again until develop moves on or `retry` is run.
#
# The uploads stay in the developer checkout's backend/media: compose.media.yml in the state folder mounts that
# folder into the containers (a symbolic link inside the mounted backend/ would point at a path the containers
# do not have).
#
# State (DEV_DEPLOY_STATE_DIR, default ~/.local/state/studiohub-dev-deploy): `config` (read on every start),
# `deployed`, `failed`, `waiting`, `paused`, `deploy.log`, `last-pass`, `compose.media.yml`, the step logs
# (`build.log`, `up.log`), the lock, and `bin/dev-auto-deploy.sh`, the copy cron runs, replaced from the deploy
# checkout after each deploy.
#
# config, or the environment:
#   DEV_DEPLOY_ROOT              the deploy checkout (written by install; default <source>/../studiohub-dev)
#   DEV_DEPLOY_SOURCE            the developer checkout that holds backend/.env.local and backend/media (written by install)
#   DEV_DEPLOY_BRANCH            the branch followed (develop)
#   DEV_DEPLOY_GITHUB_REPO       owner/name on GitHub (read from the origin URL)
#   DEV_DEPLOY_GITHUB_TOKEN_FILE a file holding a read-only token for the GitHub API (default: `gh auth token`
#                                when gh is signed in; without either, GitHub allows 60 requests an hour per
#                                address, shared with the production server's checks)
#   DEV_DEPLOY_REQUIRED_CHECKS   workflows that must pass ("CI")
#   DEV_DEPLOY_IF_RUN_CHECKS     workflows that must pass when they ran for the commit ("Containers")
#   DEV_DEPLOY_HEALTH_TIMEOUT    seconds to wait for the new stack (300)
#   DEV_DEPLOY_SITE_URL          address checked after the switch (http://localhost)

set -euo pipefail
export PATH="/usr/local/bin:/usr/bin:/bin:${PATH:-}"

STATE="${DEV_DEPLOY_STATE_DIR:-$HOME/.local/state/studiohub-dev-deploy}"
mkdir -p "$STATE"
chmod 700 "$STATE"
# shellcheck disable=SC1091
[ -r "$STATE/config" ] && . "$STATE/config"

ROOT="${DEV_DEPLOY_ROOT:-}"
SOURCE="${DEV_DEPLOY_SOURCE:-}"
BRANCH="${DEV_DEPLOY_BRANCH:-develop}"
REQUIRED_CHECKS="${DEV_DEPLOY_REQUIRED_CHECKS:-CI}"
IF_RUN_CHECKS="${DEV_DEPLOY_IF_RUN_CHECKS:-Containers}"
HEALTH_TIMEOUT="${DEV_DEPLOY_HEALTH_TIMEOUT:-300}"
SITE_URL="${DEV_DEPLOY_SITE_URL:-http://localhost}"
SERVICES=(django celery celery-media celery-beat nginx)
# The dev containers run as the developer (compose.dev.yml), so what they write stays theirs.
export HOST_UID HOST_GID
HOST_UID="$(id -u)"
HOST_GID="$(id -g)"

log() { printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >> "$STATE/deploy.log"; printf '%s\n' "$*"; }
die() { echo "dev-auto-deploy.sh: $*" >&2; exit 1; }

need_root() {
    [ -n "$ROOT" ] && [ -e "$ROOT/.git" ] || die "DEV_DEPLOY_ROOT is not set to the deploy checkout (run install)"
    [ -n "$SOURCE" ] && [ -r "$SOURCE/backend/.env.local" ] || die "DEV_DEPLOY_SOURCE has no backend/.env.local"
    cd "$ROOT"
    COMPOSE=(docker compose -f infrastructure/compose/compose.yml -f infrastructure/compose/compose.dev.yml
             -f "$STATE/compose.media.yml")
}

# The developer checkout's uploads, mounted where the dev stack keeps them.
write_media_override() {
    local media="$SOURCE/backend/media" svc
    mkdir -p "$media" "$ROOT/backend/media"
    {
        echo "# Written by dev-auto-deploy.sh: the uploads of $SOURCE, not of the deploy checkout."
        echo "services:"
        for svc in django celery celery-media celery-beat flower; do
            printf '  %s:\n    volumes:\n      - %s:/app/media\n' "$svc" "$media"
        done
        printf '  nginx:\n    volumes:\n      - %s:/media:ro\n' "$media"
    } > "$STATE/compose.media.yml"
}

# Every input the deploy checkout needs and git does not hold.
prepare_checkout() {
    write_media_override
    install -m 600 "$SOURCE/backend/.env.local" "$ROOT/backend/.env.local"
}

image_id() { docker image inspect -f '{{.Id}}' "$1" 2>/dev/null || true; }

github_repo() {
    if [ -n "${DEV_DEPLOY_GITHUB_REPO:-}" ]; then echo "$DEV_DEPLOY_GITHUB_REPO"; return; fi
    git -C "$ROOT" remote get-url origin | sed -E 's#^(git@github\.com:|https://github\.com/)##; s#\.git$##'
}

github_token() {
    if [ -n "${DEV_DEPLOY_GITHUB_TOKEN_FILE:-}" ] && [ -r "$DEV_DEPLOY_GITHUB_TOKEN_FILE" ]; then
        tr -d '[:space:]' < "$DEV_DEPLOY_GITHUB_TOKEN_FILE"
    elif command -v gh > /dev/null; then
        gh auth token 2> /dev/null || true
    fi
}

# green | wait | red:<workflow>=<conclusion>,...  for the push runs of one commit (as auto-deploy.sh reads them).
checks_state() {
    local sha="$1" token json
    token="$(github_token)"
    local args=(-fsS -m 20 -H "Accept: application/vnd.github+json")
    [ -n "$token" ] && args+=(-H "Authorization: Bearer $token")
    json="$(curl "${args[@]}" "https://api.github.com/repos/$(github_repo)/actions/runs?head_sha=$sha&event=push&per_page=100")" \
        || { echo "unreadable"; return; }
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
        waiting = waiting or name in required
        continue
    if run.get("status") != "completed":
        waiting = True
    elif run.get("conclusion") != "success":
        red.append("%s=%s" % (name, run.get("conclusion")))
print("red:" + ",".join(red) if red else ("wait" if waiting else "green"))
' <<< "$json"
}

# The site answers with this version and an operational status, and no deployed container is restarting.
wait_healthy() {
    local version="$1" deadline=$((SECONDS + HEALTH_TIMEOUT)) states="" answer="" status="" reloaded=""
    while [ "$SECONDS" -lt "$deadline" ]; do
        states="$("${COMPOSE[@]}" ps --format '{{.Service}} {{.State}}' "${SERVICES[@]}" 2>/dev/null || true)"
        if [ "$(grep -c ' running$' <<< "$states")" -eq "${#SERVICES[@]}" ]; then
            # A new django container has a new address; nginx resolved the old one when it started.
            if [ -z "$reloaded" ]; then
                docker exec vfx-platform-nginx-1 nginx -s reload > /dev/null 2>&1 && reloaded=1
            fi
            answer="$(curl -s -m 10 "$SITE_URL/api/v1/info/version/" || true)"
            status="$(curl -s -m 10 "$SITE_URL/api/v1/info/status/" || true)"
            if grep -q "\"version\":\"$version\"" <<< "$answer" && grep -q '"status":"operational"' <<< "$status"; then
                return 0
            fi
        fi
        sleep 5
    done
    log "  not healthy after ${HEALTH_TIMEOUT}s: $(tr '\n' ';' <<< "$states") version answer: ${answer:-none}"
    return 1
}

restore_previous() {
    local prev="$1" img id
    while read -r img id; do
        [ -n "$id" ] && docker tag "$id" "$img:latest"
    done < "$STATE/previous-images"
    git checkout -q --detach "$prev"
}

refresh_copy() {
    # A commit from before this script keeps the installed copy.
    [ -r "$ROOT/infrastructure/scripts/dev-auto-deploy.sh" ] || return 0
    mkdir -p "$STATE/bin"
    cp "$ROOT/infrastructure/scripts/dev-auto-deploy.sh" "$STATE/bin/.dev-auto-deploy.sh.new"
    chmod 700 "$STATE/bin/.dev-auto-deploy.sh.new"
    mv -f "$STATE/bin/.dev-auto-deploy.sh.new" "$STATE/bin/dev-auto-deploy.sh"
}

deploy() {
    local target="$1" prev version svc services img id
    prev="$(git rev-parse HEAD)"
    if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
        log "ERROR $target: the deploy checkout $ROOT has local changes to tracked files; not deploying"
        exit 1
    fi
    git fetch -q --tags origin
    git checkout -q --detach "$target"
    prepare_checkout
    version="$(git describe --tags)"
    services=("${SERVICES[@]}")
    # The assistant only where it runs (profile assistant), and only when its code changed.
    if grep -qx vfx-platform-assistant-1 <<< "$(docker ps --format '{{.Names}}')" \
        && ! git diff --quiet "$prev" "$target" -- assistant infrastructure/docker/assistant 2> /dev/null; then
        services+=(assistant)
    fi
    log "DEPLOY $target ($version), replacing $prev: ${services[*]}"

    : > "$STATE/previous-images"
    for svc in "${services[@]}"; do
        img="vfx-platform-$svc"
        echo "$img $(image_id "$img:latest")" >> "$STATE/previous-images"
    done

    if ! APP_VERSION="$version" COMPOSE_PROFILES=assistant "${COMPOSE[@]}" build --build-arg APP_VERSION="$version" "${services[@]}" \
        > "$STATE/build.log" 2>&1; then
        log "FAILED $target: the build failed (tail of $STATE/build.log: $(tail -3 "$STATE/build.log" | tr '\n' ' ')); the dev stack is untouched"
        echo "$target" > "$STATE/failed"
        restore_previous "$prev"
        exit 1
    fi

    COMPOSE_PROFILES=assistant "${COMPOSE[@]}" up -d --no-deps --no-build "${services[@]}" > "$STATE/up.log" 2>&1 || true
    if wait_healthy "$version"; then
        echo "$target" > "$STATE/deployed"
        rm -f "$STATE/failed" "$STATE/waiting"
        while read -r img id; do
            [ -n "$id" ] && [ "$id" != "$(image_id "$img:latest")" ] && docker rmi "$id" > /dev/null 2>&1 || true
        done < "$STATE/previous-images"
        refresh_copy
        log "OK $target ($version) is live on $SITE_URL"
        return 0
    fi

    log "FAILED $target ($version): the new stack did not become healthy (see $STATE/up.log, docker logs vfx-platform-django-1); putting $prev back"
    echo "$target" > "$STATE/failed"
    restore_previous "$prev"
    prepare_checkout
    COMPOSE_PROFILES=assistant "${COMPOSE[@]}" up -d --no-deps --no-build "${services[@]}" > "$STATE/up.log" 2>&1 || true
    if wait_healthy "$(git describe --tags)"; then
        log "  rolled back: $prev ($(git describe --tags)) is live again"
    else
        log "  THE ROLLBACK DID NOT BECOME HEALTHY EITHER: the dev stack needs attention"
    fi
    exit 1
}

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
    PASS_RESULT="paused: $(cat "$STATE/paused" 2>/dev/null || true)"
    [ ! -e "$STATE/paused" ] || exit 0

    local target deployed state
    PASS_RESULT="could not reach origin (git ls-remote)"
    target="$(timeout 60 git ls-remote origin "refs/heads/$BRANCH" | cut -f1)" || exit 0
    PASS_RESULT="no branch $BRANCH on origin"
    [ -n "$target" ] || exit 0
    deployed="$(cat "$STATE/deployed" 2>/dev/null || true)"
    PASS_RESULT="up to date: $BRANCH is ${target:0:8}, deployed"
    [ "$target" != "$deployed" ] || exit 0
    PASS_RESULT="$BRANCH ${target:0:8} was skipped (failed or red checks): waiting for a new commit or retry"
    [ "$target" != "$(cat "$STATE/failed" 2>/dev/null || true)" ] || exit 0

    PASS_RESULT="reading the checks of ${target:0:8}"
    state="$(checks_state "$target")"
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
            log "SKIP $target: checks did not pass (${state#red:}); the dev stack keeps ${deployed:0:8}" ;;
        *)
            PASS_RESULT="could not read the checks of ${target:0:8} (tried again next pass)" ;;
    esac
}

cmd_status() {
    local deployed
    deployed="$(cat "$STATE/deployed" 2>/dev/null || echo none)"
    echo "checkout:  ${ROOT:-not installed} (uploads and backend/.env.local from ${SOURCE:-?})"
    if [ -n "$ROOT" ] && [ "$deployed" != none ]; then
        echo "deployed:  $deployed ($(git -C "$ROOT" describe --tags "$deployed" 2>/dev/null || echo '?'))"
    else
        echo "deployed:  $deployed"
    fi
    echo "site says: $(curl -s -m 10 "$SITE_URL/api/v1/info/version/" || echo 'no answer')"
    echo "stack in:  $(docker inspect vfx-platform-django-1 --format '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' 2>/dev/null || echo 'not running')"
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
    [ -e "$STATE/failed" ] && echo "skipped:   $(cat "$STATE/failed") (failed or red checks; 'retry' to try it again)"
    [ -e "$STATE/paused" ] && echo "PAUSED:    $(cat "$STATE/paused")"
    echo "cron:      $(crontab -l 2>/dev/null | grep -F "$STATE/bin/dev-auto-deploy.sh" || echo 'not installed')"
    echo "--- last entries of $STATE/deploy.log"
    tail -n 15 "$STATE/deploy.log" 2>/dev/null || true
}

cmd_install() {
    local here
    here="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
    SOURCE="${DEV_DEPLOY_SOURCE:-$(git -C "$here" worktree list --porcelain | awk 'NR == 1 {print $2}')}"
    ROOT="${DEV_DEPLOY_ROOT:-$(realpath -m "$SOURCE/../studiohub-dev")}"
    [ -r "$SOURCE/backend/.env.local" ] || die "$SOURCE/backend/.env.local is missing"
    if [ ! -e "$ROOT/.git" ]; then
        git -C "$SOURCE" fetch -q origin "$BRANCH"
        git -C "$SOURCE" worktree add -q --detach "$ROOT" "origin/$BRANCH"
    fi
    if [ ! -e "$STATE/config" ]; then
        (umask 077; printf 'DEV_DEPLOY_ROOT=%q\nDEV_DEPLOY_SOURCE=%q\n' "$ROOT" "$SOURCE" > "$STATE/config")
    fi
    mkdir -p "$STATE/bin"
    cp "${BASH_SOURCE[0]}" "$STATE/bin/dev-auto-deploy.sh"
    chmod 700 "$STATE/bin/dev-auto-deploy.sh"
    local line="*/2 * * * * $STATE/bin/dev-auto-deploy.sh run > /dev/null 2>> $STATE/cron.log"
    if ! grep -qF "$STATE/bin/dev-auto-deploy.sh run" <<< "$(crontab -l 2>/dev/null || true)"; then
        { crontab -l 2>/dev/null || true; echo "$line"; } | crontab -
    fi
    # Nothing is recorded as deployed: the first pass moves the dev stack onto the deploy checkout.
    log "INSTALLED: deploy checkout $ROOT, uploads and backend/.env.local from $SOURCE"
    cmd_status
}

cmd_uninstall() {
    crontab -l 2>/dev/null | grep -vF "$STATE/bin/dev-auto-deploy.sh run" | crontab -
    log "UNINSTALLED (cron entry removed; the deploy checkout $ROOT is kept)"
}

case "${1:-}" in
    install) cmd_install ;;
    run) cmd_run ;;
    status) cmd_status ;;
    pause) shift; echo "${*:-paused by hand} ($(date -u +%Y-%m-%dT%H:%M:%SZ))" > "$STATE/paused"; log "PAUSED: $(cat "$STATE/paused")" ;;
    resume) rm -f "$STATE/paused"; log "RESUMED" ;;
    retry) rm -f "$STATE/failed" "$STATE/waiting" "$STATE/deployed"; log "RETRY: develop's newest commit is deployed on the next pass" ;;
    uninstall) cmd_uninstall ;;
    checks)
        need_root
        sha="${2:-$(timeout 60 git ls-remote origin "refs/heads/$BRANCH" | cut -f1)}"
        echo "$sha $(checks_state "$sha")" ;;
    *) sed -n '6,17p' "$0"; exit 2 ;;
esac
