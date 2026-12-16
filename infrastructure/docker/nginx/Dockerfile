# The web entry point: nginx serves the built React application (frontend/) and proxies /api/ and
# /health/ to Django (default.conf). One origin, so the browser needs no CORS and the app calls the
# API with relative URLs (VITE_API_URL is left empty on purpose).

# ---------------------------------------------------------------------------
# Build the frontend: the same Node major and pnpm version as CI's frontend job.

FROM node:26-alpine@sha256:86e5f875d14818ce8131f24a3e8936c20694140045b8f03b645e60534852424e AS frontend

WORKDIR /frontend

# Node 25 and later ship without corepack: pnpm is installed with npm, exactly as CI does.
RUN npm install --global pnpm@10.12.1

COPY frontend/package.json frontend/pnpm-lock.yaml frontend/pnpm-workspace.yaml ./

RUN pnpm install --frozen-lockfile

COPY frontend/ ./

# Only the browser bundle: the Node server (server.ts) is for local development, not this image.
ENV VITE_API_URL=""
# bundle-report.html (rollup-plugin-visualizer) maps every dependency: not something to publish.
RUN pnpm exec vite build && rm -f dist/bundle-report.html

# ---------------------------------------------------------------------------

FROM nginx:1.31-alpine@sha256:713fc2ebfd92e8217db451477182ee91944b123d2b1ee9fd5a8c6e91ca6c3a11

RUN rm -f /etc/nginx/conf.d/default.conf

COPY infrastructure/docker/nginx/nginx.conf /etc/nginx/nginx.conf
COPY infrastructure/docker/nginx/default.conf /etc/nginx/conf.d/default.conf
COPY infrastructure/docker/nginx/security-headers.conf /etc/nginx/security-headers.conf

COPY --from=frontend /frontend/dist/ /usr/share/nginx/html/

# The base image trails Alpine's security fixes. Kept after the COPY above on purpose: the server builds with the layer
# cache, and an earlier step would run once and then be reused; here it runs again whenever the frontend changes.
RUN apk upgrade --no-cache

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
