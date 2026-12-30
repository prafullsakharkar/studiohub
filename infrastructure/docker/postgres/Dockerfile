FROM postgres:19@sha256:a3b48114862b375a73475637947e96ac529f8833eb805f85e9b3c7257e5f03e8

RUN apt-get update && apt-get install -y --no-install-recommends \
     postgresql-contrib \
     curl \
     && rm -rf /var/lib/apt/lists/*

COPY infrastructure/docker/postgres/init.sql \
     /docker-entrypoint-initdb.d/

COPY infrastructure/docker/postgres/healthcheck.sh \
     /healthcheck.sh

RUN chmod +x /healthcheck.sh
