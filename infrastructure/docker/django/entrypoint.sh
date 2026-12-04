#!/bin/sh

set -e

echo "Waiting for database..."

until python - <<EOF
import socket
import os

# The database the application connects to (DB_HOST/DB_PORT); POSTGRES_HOST/PORT only when unset. The
# dev stack (make up) has no postgres container: it uses the database backend/.env.local names.
host = os.getenv("DB_HOST") or os.getenv("POSTGRES_HOST", "postgres")
port = int(os.getenv("DB_PORT") or os.getenv("POSTGRES_PORT", 5432))

try:
    socket.create_connection((host, port), timeout=2)
    print("Database available")
except Exception:
    raise SystemExit(1)
EOF
do
    sleep 2
done

echo "Database is ready."

exec "$@"
