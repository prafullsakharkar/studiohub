#!/bin/sh
#
# Starts the log collector: prepares the folder, deletes old files every hour, runs Vector.

set -eu

KEEP_DAYS="${LOG_FILES_KEEP_DAYS:-90}"
case "$KEEP_DAYS" in
    ''|*[!0-9]*|0) echo "LOG_FILES_KEEP_DAYS must be a whole number of days above 0, not '$KEEP_DAYS'" >&2; exit 1 ;;
esac

# A folder Docker had to create belongs to root and is open to everyone on the host. Give it to the account that
# owns the checkout, and to nobody else: the logs hold addresses, user ids and paths. A folder that already has
# another owner is left as it is, so a group can be let in by hand.
if [ "$(stat -c %u /logs)" = 0 ]; then
    chmod 700 /logs
    chown "$(stat -c %u:%g /owner)" /logs
fi

delete_old() {
    find /logs -maxdepth 1 -type f -name '*-[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9].log' \
        -mtime "+$KEEP_DAYS" -print -delete | sed 's/^/deleted old log file: /'
}

( while :; do delete_old || true; sleep 3600; done ) &

# Vector starts a thread per CPU and each takes memory (about 750 MB on a 112-core host). Two are plenty.
exec vector --threads 2 --config /etc/vector/vector.yaml
