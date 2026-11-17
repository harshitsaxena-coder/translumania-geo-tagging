# syntax=docker/dockerfile:1.7
# Frontend service (E1-14): the two web apps + the web server that forwards /api to the backend.
# Build context: repository root (needs the pnpm workspace).
FROM node:22.12-alpine AS build
WORKDIR /repo
COPY package.json pnpm-workspace.yaml pnpm-lock.yaml tsconfig.base.json ./
COPY packages ./packages
COPY apps ./apps
# Google Maps for the dashboard (E13-4), baked in at build time; empty = OpenStreetMap maps.
# A Maps key is public by design (restrict it in Google Cloud to our addresses).
ARG VITE_GOOGLE_MAPS_API_KEY=""
ARG VITE_GOOGLE_MAPS_MAP_ID=""
ENV VITE_GOOGLE_MAPS_API_KEY=$VITE_GOOGLE_MAPS_API_KEY VITE_GOOGLE_MAPS_MAP_ID=$VITE_GOOGLE_MAPS_MAP_ID
# Optional extra CA for TLS-inspecting proxies (see services/api/Dockerfile).
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -s /run/secrets/extra_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/extra_ca; fi && \
    npm install -g pnpm@10.28.0 --no-fund --no-audit && pnpm install --frozen-lockfile && pnpm --filter "./apps/*" build

# Stable nginx branch on a current Alpine; rebuilt upstream for security fixes (E14-4: Trivy).
FROM nginxinc/nginx-unprivileged:1.30-alpine3.24
# Take Alpine security fixes released after the base image was built, then drop back to the
# image's unprivileged user (uid 101).
USER root
RUN apk upgrade --no-cache && apk add --no-cache ca-certificates
USER 101
COPY infra/nginx/nginx.conf /etc/nginx/nginx.conf
COPY infra/nginx/snippets /etc/nginx/snippets
COPY infra/nginx/sites /etc/nginx/sites
COPY infra/nginx/allowlist/admin.conf /etc/nginx/allowlist/admin.conf
# Where the backend's API gateway is, rendered into /tmp/backend.conf when the container starts
# (the image's envsubst step; the file system is read-only, /tmp is a tmpfs).
COPY infra/nginx/templates /etc/nginx/templates
ENV NGINX_ENVSUBST_OUTPUT_DIR=/tmp \
    BACKEND_SCHEME=http BACKEND_HOST=api-gateway BACKEND_PORT=8090
COPY --from=build /repo/apps/admin-web/dist /usr/share/nginx/html/admin
COPY --from=build /repo/apps/field-web/dist /usr/share/nginx/html/field
EXPOSE 8080 8081
