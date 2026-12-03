#!/bin/sh
#
# Production process launcher.
#
# Migrations are intentionally NOT run here — they must be executed as an
# explicit, controlled deployment step (see compose.prod.yml / deployment docs).
# This script only collects static assets and starts the ASGI server.

set -eu

echo "Running deployment checks..."
python manage.py check --deploy --fail-level ERROR

echo "Collecting static files..."
python manage.py collectstatic --noinput

# Serve HTTPS to the reverse proxy when a certificate is given (compose.prod.yml sets these from the
# tls-init job): the proxy-to-application hop is encrypted and the proxy verifies it (TPN review TM-009).
if [ -n "${DJANGO_TLS_CERTFILE:-}" ] && [ -n "${DJANGO_TLS_KEYFILE:-}" ]; then
    echo "Starting Uvicorn (TLS)..."
    set -- --ssl-certfile "$DJANGO_TLS_CERTFILE" --ssl-keyfile "$DJANGO_TLS_KEYFILE"
else
    echo "Starting Uvicorn..."
    set --
fi

# Under ASGI Django does not reuse a request's database connection: with a persistent lifetime each
# request would leave one open until PostgreSQL refuses new clients (CR-64; Django's documentation:
# "When using ASGI, persistent connections should be disabled"). Close it at the end of each request
# unless the environment says otherwise. Only this server: Celery and runserver keep theirs.
export DB_CONN_MAX_AGE="${DB_CONN_MAX_AGE:-0}"

exec uvicorn config.asgi:application \
    --host 0.0.0.0 \
    --port 8000 \
    --workers "${WEB_CONCURRENCY:-2}" \
    --proxy-headers \
    --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-${TRUSTED_PROXY_IPS:-127.0.0.1}}" \
    "$@"
