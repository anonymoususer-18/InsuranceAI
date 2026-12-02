# Build from the repo root:  docker build -f frontend/Dockerfile .
FROM node:22-alpine AS build
WORKDIR /srv
COPY package.json package-lock.json ./
COPY gateway/package.json gateway/package.json
COPY frontend/package.json frontend/package.json
RUN npm ci --workspace frontend --include-workspace-root=false
COPY frontend frontend
RUN npm run build --workspace frontend

FROM nginxinc/nginx-unprivileged:1.27-alpine
COPY frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /srv/frontend/dist /usr/share/nginx/html
EXPOSE 8080
