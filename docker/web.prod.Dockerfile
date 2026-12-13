FROM node:22-slim AS build

RUN apt-get update \
 && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /web

COPY frontend/ ./
RUN npm ci --no-audit --no-fund --loglevel=error
RUN npm run build

FROM caddy:2

COPY docker/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /web/dist/pwa /srv
