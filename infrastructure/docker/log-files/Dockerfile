# The log collector (docs/07-deployment/log-files.md): Vector with its configuration baked in, so a deploy that
# changes it recreates the container, and one that cannot fetch it fails at the build, before anything is switched.
FROM timberio/vector:0.63.0-alpine@sha256:de96ff111a4a060b655d75d0d2a3ced2e6d8c83399803b726e4800fc2a1dd343

COPY infrastructure/docker/log-files/vector.yaml /etc/vector/vector.yaml
COPY infrastructure/docker/log-files/start.sh /start.sh

# The base image trails Alpine's security fixes.
RUN apk upgrade --no-cache \
    && chmod 755 /start.sh \
    && mkdir -p /logs \
    && vector validate --no-environment /etc/vector/vector.yaml

ENTRYPOINT ["/start.sh"]
