# syntax=docker/dockerfile:1

FROM node:22-slim AS source

ARG LIVESYNC_VERSION=0.25.83
ARG LIVESYNC_COMMIT=977d50566d664c4e94eb2bb3047c00b8e1e21eb1

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates git \
    && rm -rf /var/lib/apt/lists/*

RUN git clone --depth 1 --branch "$LIVESYNC_VERSION" --recurse-submodules --shallow-submodules \
        https://github.com/vrtmrz/obsidian-livesync.git /source \
    && test "$(git -C /source rev-parse HEAD)" = "$LIVESYNC_COMMIT"

FROM node:22-slim AS builder

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 make g++ \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build
COPY --from=source /source/ ./
RUN npm install \
    && cd src/apps/cli \
    && npm run build

FROM node:22-slim AS runtime-deps

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 make g++ \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /deps
COPY --from=source /source/src/apps/cli/package.json ./package.json
RUN npm install --omit=dev

FROM node:22-slim

WORKDIR /app
COPY --from=runtime-deps /deps/node_modules ./node_modules
COPY --from=builder /build/src/apps/cli/dist ./dist
COPY --from=source /source/src/apps/cli/docker-entrypoint.sh /usr/local/bin/livesync-cli
COPY deploy/livesync-cli/generate-setup-uri.mjs /app/generate-setup-uri.mjs
COPY deploy/livesync-cli/entrypoint.sh /usr/local/bin/knowledge-livesync-entrypoint

RUN chmod 0755 /usr/local/bin/livesync-cli /usr/local/bin/knowledge-livesync-entrypoint

ENTRYPOINT ["knowledge-livesync-entrypoint"]
