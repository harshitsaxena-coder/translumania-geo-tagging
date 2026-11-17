#!/usr/bin/env bash
# `make guides` (E12-17): regenerates the Help screenshots (apps/*/public/help) and the PDF guides
# (docs/guides) from a CLEAN demo database, so the pictures show tidy demo names, not test data.
#
# Needs: native Postgres (Homebrew), the vision service on :8100, and `make local-up` (photo
# storage). Uses spare ports (API 8012, admin 5185, field 5184) and stops everything it started.
# The database `geo_guides` is recreated each run; your dev database is not touched.
set -euo pipefail

cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH"
DB_URL="postgresql+asyncpg://geo:geo_dev_password@127.0.0.1:5432/geo_guides"
LOGS="$(mktemp -d)"
PIDS=()
cleanup() {
  for pid in "${PIDS[@]}"; do kill "$pid" 2>/dev/null || true; done
  # Anything still listening on our spare ports (e.g. a server started by a wrapper).
  for port in 8012 5185 5184; do
    lsof -nP -iTCP:"$port" -sTCP:LISTEN -t 2>/dev/null | xargs kill 2>/dev/null || true
  done
  rm -rf "$LOGS" test-results # failure screenshots can show a typed password
}
trap cleanup EXIT

curl -sf -o /dev/null http://127.0.0.1:8100/healthz || { echo "Start the vision service on :8100 first." >&2; exit 1; }
curl -s -o /dev/null http://127.0.0.1:8333/ || { echo "Start photo storage first: make local-up" >&2; exit 1; }

echo "guides: fresh demo database"
dropdb -h 127.0.0.1 --if-exists geo_guides
createdb -h 127.0.0.1 -O geo geo_guides
PASSWORD="Guides-$(openssl rand -hex 12)" # throwaway, never stored
(cd services/api && GEO_DATABASE_URL="$DB_URL" uv run alembic upgrade head >/dev/null)
(cd services/api && GEO_DATABASE_URL="$DB_URL" GEO_BOOTSTRAP_PASSWORD="$PASSWORD" \
  uv run python -m app.cli create-admin --email priya.mehta@example.com --name "Priya Mehta" >/dev/null)

echo "guides: starting the API and both apps"
# exec: the recorded PID is the server itself, so the cleanup stops it.
(cd services/api && exec env GEO_DATABASE_URL="$DB_URL" GEO_REFRESH_COOKIE_SECURE=false \
  GEO_TAG_BASE_URL=http://localhost:5184 GEO_ADMIN_BASE_URL=http://localhost:5185 GEO_SMTP_HOST= \
  GEO_CORS_ORIGINS='["http://localhost:5185","http://localhost:5184"]' \
  uv run uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8012 >"$LOGS/api.log" 2>&1) &
PIDS+=($!)
GEO_API_PROXY=http://127.0.0.1:8012 pnpm --filter @geo/admin-web exec vite --port 5185 --strictPort \
  >"$LOGS/admin.log" 2>&1 &
PIDS+=($!)
GEO_API_PROXY=http://127.0.0.1:8012 pnpm --filter @geo/field-web exec vite --port 5184 --strictPort \
  >"$LOGS/field.log" 2>&1 &
PIDS+=($!)
for url in http://127.0.0.1:8012/readyz http://localhost:5185/ http://localhost:5184/; do
  for _ in $(seq 1 60); do curl -sf -o /dev/null "$url" && break; sleep 1; done
done

echo "guides: taking screenshots and printing PDFs"
find apps/admin-web/public/help apps/field-web/public/help -name "*.jpg" -delete 2>/dev/null || true
find docs/guides -name "*.pdf" -delete 2>/dev/null || true
E2E_ADMIN_URL=http://localhost:5185 E2E_FIELD_URL=http://localhost:5184 \
  E2E_ADMIN_EMAIL=priya.mehta@example.com E2E_ADMIN_PASSWORD="$PASSWORD" \
  pnpm exec playwright test -c playwright.guides.config.ts
echo "guides: done (apps/*/public/help, docs/guides)"
