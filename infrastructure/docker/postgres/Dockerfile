FROM postgres:19@sha256:4ea94de574c17f0372722806c949757050fbb1cd7648410fe45d6bba275cc00e

RUN apt-get update && apt-get install -y --no-install-recommends \
     postgresql-contrib \
     curl \
     && rm -rf /var/lib/apt/lists/*

COPY infrastructure/docker/postgres/init.sql \
     /docker-entrypoint-initdb.d/

COPY infrastructure/docker/postgres/healthcheck.sh \
     /healthcheck.sh

RUN chmod +x /healthcheck.sh
