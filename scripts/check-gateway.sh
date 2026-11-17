#!/usr/bin/env bash
# Validates the gateway's nginx config in both modes (E14-1), using the built image:
#   - plain HTTP (sites/http.conf, as shipped in the image)
#   - TLS (sites-tls/ + throwaway self-signed certificates) with the restrictive allowlist example
# Usage: ./scripts/check-gateway.sh [image]   (default: geo-tagging-gateway, built by `make up`)
set -euo pipefail

IMAGE="${1:-geo-tagging-gateway}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

run_test() {
  # Upstream hosts must resolve for nginx -t; they are never contacted.
  docker run --rm --add-host api:127.0.0.1 --add-host seaweedfs:127.0.0.1 --read-only --tmpfs /tmp "$@" "$IMAGE" nginx -t -q
}

echo "gateway: HTTP config"
run_test

for app in admin field; do
  mkdir -p "$WORK/tls/$app"
  openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 1 \
    -subj "/CN=$app.test" -keyout "$WORK/tls/$app/privkey.pem" \
    -out "$WORK/tls/$app/fullchain.pem" 2>/dev/null
done
chmod -R a+rX "$WORK/tls"

echo "gateway: TLS config + allowlist example"
run_test \
  -v "$ROOT/infra/nginx/sites-tls:/etc/nginx/sites:ro" \
  -v "$WORK/tls:/etc/nginx/tls:ro" \
  -v "$ROOT/infra/nginx/allowlist/admin.example.conf:/etc/nginx/allowlist/admin.conf:ro"

echo "gateway: OK"
