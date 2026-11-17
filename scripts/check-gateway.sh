#!/usr/bin/env bash
# Validates both gateways' nginx config (E14-1, E1-14), using the built images:
#   - web (frontend): plain HTTP (sites/http.conf, as shipped) and TLS (sites-tls/ + throwaway
#     self-signed certificates) with the restrictive allowlist example;
#   - api-gateway (backend): plain HTTP (api-sites/) and TLS (api-sites-tls/ + a test certificate).
# The web image renders its backend address at start (envsubst), so its checks run through the
# image's entrypoint, exactly as in production.
# Usage: ./scripts/check-gateway.sh [web-image] [api-gateway-image]
#   (default: geo-tagging-web geo-tagging-api-gateway, built by `make up`)
set -euo pipefail

WEB_IMAGE="${1:-geo-tagging-web}"
API_IMAGE="${2:-geo-tagging-api-gateway}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

run_test() {
  # Upstream hosts must resolve for nginx -t; they are never contacted.
  local image="$1"
  shift
  docker run --rm --add-host api:127.0.0.1 --add-host seaweedfs:127.0.0.1 \
    --add-host api-gateway:127.0.0.1 --read-only --tmpfs /tmp:mode=1777 "$@" "$image" nginx -t -q
}

for name in admin field api; do
  mkdir -p "$WORK/tls/$name"
  openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 1 \
    -subj "/CN=$name.test" -keyout "$WORK/tls/$name/privkey.pem" \
    -out "$WORK/tls/$name/fullchain.pem" 2>/dev/null
done
chmod -R a+rX "$WORK/tls"

echo "web: HTTP config (backend on the shared network)"
run_test "$WEB_IMAGE"

echo "web: HTTPS backend on another server"
run_test "$WEB_IMAGE" --add-host api.test:127.0.0.1 \
  -e BACKEND_SCHEME=https -e BACKEND_HOST=api.test -e BACKEND_PORT=443

echo "web: TLS config + allowlist example"
run_test "$WEB_IMAGE" \
  -v "$ROOT/infra/nginx/sites-tls:/etc/nginx/sites:ro" \
  -v "$WORK/tls:/etc/nginx/tls:ro" \
  -v "$ROOT/infra/nginx/allowlist/admin.example.conf:/etc/nginx/allowlist/admin.conf:ro"

echo "api-gateway: HTTP config"
run_test "$API_IMAGE"

echo "api-gateway: TLS config + trusted proxies"
run_test "$API_IMAGE" \
  -v "$ROOT/infra/nginx/api-sites-tls:/etc/nginx/sites:ro" \
  -v "$WORK/tls:/etc/nginx/tls:ro" \
  -v "$ROOT/infra/nginx/trusted-proxies/default.conf:/etc/nginx/trusted-proxies.conf:ro"

echo "gateways: OK"
