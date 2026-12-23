# The log collector (docs/07-deployment/log-files.md): Vector with its configuration baked in, so a deploy that
# changes it recreates the container, and one that cannot fetch it fails at the build, before anything is switched.
FROM timberio/vector:0.64.0-alpine@sha256:27d3b143120b514d456d5bb0efbce544971321cbefe158c57995506fe45608c7

COPY infrastructure/docker/log-files/vector.yaml /etc/vector/vector.yaml
COPY infrastructure/docker/log-files/start.sh /start.sh

# The base image trails Alpine's security fixes.
RUN apk upgrade --no-cache \
    && chmod 755 /start.sh \
    && mkdir -p /logs \
    && vector validate --no-environment /etc/vector/vector.yaml

ENTRYPOINT ["/start.sh"]
