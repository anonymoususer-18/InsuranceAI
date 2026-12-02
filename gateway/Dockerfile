# Build from the repo root:  docker build -f gateway/Dockerfile .
FROM node:22-alpine

ENV NODE_ENV=production
WORKDIR /srv

# npm workspaces need every workspace manifest present for `npm ci`.
COPY package.json package-lock.json ./
COPY gateway/package.json gateway/package.json
COPY frontend/package.json frontend/package.json
RUN npm ci --omit=dev --workspace gateway --include-workspace-root=false --ignore-scripts \
    && npm cache clean --force

COPY gateway/src gateway/src

USER node
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=3s --retries=5 \
  CMD wget -qO- http://127.0.0.1:8080/health > /dev/null || exit 1

CMD ["node", "gateway/src/server.js"]
