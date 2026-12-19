# The web app (contracts sections 16 and 17): Next.js built in a Node 22 image, served from the
# standalone output by a non-root user. The browser reaches the API through /api (next.config.mjs).

# node:22.24.0-bookworm-slim -> sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070
FROM node:22.24.0-bookworm-slim@sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070 AS build
ARG PNPM_VERSION=12.27.0
ARG TELLER_API_URL=http://api:8000
ARG NEXT_PUBLIC_TELLER_MOCK=0
ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0 NEXT_TELEMETRY_DISABLED=1 \
    TELLER_API_URL=${TELLER_API_URL} NEXT_PUBLIC_TELLER_MOCK=${NEXT_PUBLIC_TELLER_MOCK}
RUN corepack enable pnpm && corepack install --global pnpm@${PNPM_VERSION}
WORKDIR /app
COPY package.json pnpm-lock.yaml ./
# pnpm-workspace.yaml (store in the dev volume) is copied after the install; here pnpm keeps its default store.
RUN pnpm install --frozen-lockfile
COPY . .
RUN pnpm build

# node:22.24.0-bookworm-slim -> sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070
FROM node:22.24.0-bookworm-slim@sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
WORKDIR /app
COPY --from=build --chown=node:node /app/.next/standalone ./
COPY --from=build --chown=node:node /app/.next/static ./.next/static
USER node
EXPOSE 3000
HEALTHCHECK --interval=5s --timeout=5s --retries=24 --start-period=10s \
  CMD ["node", "-e", "fetch('http://127.0.0.1:3000/').then(r => process.exit(r.ok ? 0 : 1), () => process.exit(1))"]
CMD ["node", "server.js"]
