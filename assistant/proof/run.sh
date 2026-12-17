#!/usr/bin/env bash
# Builds the assistant's image and proves what its container can and cannot reach. Starts only its own containers and
# removes them at the end.
set -euo pipefail
cd "$(dirname "$0")"
compose() { docker compose -f compose.yml "$@"; }
trap 'compose down --volumes --timeout 2 >/dev/null 2>&1' EXIT

docker build -q -f ../../infrastructure/docker/assistant/Dockerfile -t studiohub-assistant:proof ../.. >/dev/null
compose up -d --quiet-pull >/dev/null 2>&1
for _ in $(seq 20); do
    compose exec -T assistant python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8010/assistant/v1/health/ready')" 2>/dev/null && break
    sleep 0.5
done

database=$(docker inspect "$(compose ps -q database)" --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}')
hosts=$(hostname -I | awk '{print $1}')

failed=0
for network in assistant-api assistant-ai; do
    id=$(docker network inspect "studiohub-assistant-proof_$network" --format '{{.Id}}')
    # An address here would open every port the host listens on to the assistant.
    address=$(ip -o addr show "br-${id:0:12}" scope global | awk '{print $4}')
    if [ -n "$address" ]; then
        echo "FAIL the host is on $network, at $address"
        failed=1
        hosts+=" ${address%%/*}"
    else
        echo "ok   the host has no address on $network"
    fi
done

echo "The stand-in database does answer a container on its own network:"
compose exec -T api python -c "import socket; socket.create_connection(('database', 5432), 2); print('ok   reached')"
echo "From the assistant's container:"
# shellcheck disable=SC2086  # one argument per address
compose exec -T assistant python /proof/check.py "$database" $hosts
exit "$failed"
