#!/usr/bin/env bash
# Regenerates the OpenAPI spec from the API code and the typed TS client types from it.
# Run after any API schema change; CI fails if the committed files are stale.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/services/api"
GEO_LOG_LEVEL=ERROR uv run --quiet python -c \
  "import json; from app.main import create_app; print(json.dumps(create_app().openapi(), indent=2, sort_keys=True))" \
  > "$ROOT/packages/api-client/openapi.json"
cd "$ROOT"
pnpm --filter @geo/api-client gen
