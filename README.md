# Geo Tagging

IVL asset registration, geo-tagging and verification platform for **Translumania** (Phase 1, 350 NFC tags).

Sales staff register consoles by tapping an NFC tag; service engineers verify them on every visit with a
fresh photo and GPS; administrators review exceptions on a web dashboard.

**Documentation** (in `docs/`):
- [`WORKLOG.md`](docs/WORKLOG.md): living context: current state, decisions, and a log of every request and change (read first)
- [`MANUAL_TESTING.md`](docs/MANUAL_TESTING.md): step-by-step manual tests of every feature
- [`TECHNICAL_GUIDE.md`](docs/TECHNICAL_GUIDE.md): use case, architecture, full stack, data model, API,
  security, configuration, every command, testing, troubleshooting
- [`PRODUCTION_PLAN.md`](docs/PRODUCTION_PLAN.md): Scope of Work analysis and delivery plan
- [`TASKS.md`](docs/TASKS.md): task breakdown and schedule
- [`progress.md`](docs/progress.md): what is done and verified
- [`progress-board.json`](docs/progress-board.json): task statuses behind the live
  [progress board](https://claude.ai/artifact/3qhj2GC4yuJ9jQKZNXR48D)
- [`deployment.md`](docs/deployment.md): production checklist
- [`nfc-tag-writing.md`](docs/nfc-tag-writing.md): tag domain, writing and locking NFC tags, 10-tag test checklist

## Repository layout

| Path | What it is |
|---|---|
| `services/api` | FastAPI core API: auth/RBAC, users, (next) tags, assets, visits, validation, alerts, audit |
| `services/vision` | Internal FastAPI service: barcode decode, label OCR, image quality (task E5) |
| `apps/admin-web` | React + Ant Design admin dashboard (desktop-first) |
| `apps/field-web` | React mobile field app (NFC landing, registration, verification) |
| `packages/api-client` | Typed API client generated from the API's OpenAPI spec + session handling |
| `packages/react-session` | React provider/hooks for the session |
| `packages/ui` | Design tokens, labels and formatters shared by both apps |
| `infra/` | Docker Compose stack, nginx gateway, Postgres role bootstrap |
| `e2e/` | Playwright browser tests against a running stack |

## Quick start (Docker)

```bash
cp infra/.env.example infra/.env   # then replace every change-me value (openssl rand -base64 48)
make up                            # admin: http://localhost:8080   field: http://localhost:8081
                                   # alert emails (local Mailpit inbox): http://localhost:8025
docker compose -f infra/docker-compose.yml --env-file infra/.env run --rm -T \
  -e GEO_BOOTSTRAP_PASSWORD='<strong password>' api \
  python -m app.cli create-admin --email you@example.com --name "Your Name"
```

### Run natively (no Docker; recommended on an 8 GB Mac)

The Docker VM holds ~6 GB; natively everything uses ~0.7 GB. Postgres runs from Homebrew.

```bash
make local-up        # SeaweedFS (photos, S3 on :8333) + Mailpit (inbox http://localhost:8025)
                     # downloaded once into tools/local (checksum-verified), data in .local-data/
cd services/api && uv run uvicorn app.main:create_app --factory --port 8010      # API
cd services/vision && uv run uvicorn app.main:create_app --factory --port 8100   # vision
GEO_API_PROXY=http://127.0.0.1:8010 pnpm --filter @geo/admin-web exec vite --port 5175
GEO_API_PROXY=http://127.0.0.1:8010 pnpm --filter @geo/field-web dev            # :5174
make local-down      # stop SeaweedFS + Mailpit
# e2e against the native apps (gateway-only checks are skipped):
E2E_NATIVE=1 E2E_ADMIN_URL=http://localhost:5175 E2E_FIELD_URL=http://localhost:5174 \
  E2E_ADMIN_EMAIL=<admin> E2E_ADMIN_PASSWORD=<password> pnpm exec playwright test
```

Use the Docker stack (`make up`) only for production-like checks (gateway headers, rate limits,
TLS config, `make security-scan`), then `docker compose -f infra/docker-compose.yml stop`.

Guides: both apps have guided tours and a Help section with real screenshots; `make guides`
regenerates the screenshots and the PDF guides in `docs/guides/` (see the Technical Guide).

Maps: run `make tiles` once (downloads ~285 MB of OpenStreetMap data for Maharashtra into
`infra/tiles/`, git-ignored) before `make up`; production uses `TILES_AREA=india` (docs/deployment.md).

Alert emails/SMS: locally every alert email lands in Mailpit; production setup (SMTP relay, the
open-source SMS Gateway for Android) is in `docs/notifications.md`.

Behind a TLS-inspecting corporate proxy, set `EXTRA_CA_FILE=./certs/<proxy-ca>.pem` (file inside
`infra/certs/`, git-ignored) so image builds trust it. The CA is used only at build time.

## Local development (without Docker)

Requires Python 3.12+, [uv](https://docs.astral.sh/uv/), Node 22+, pnpm 10, PostgreSQL 16. On macOS:

```bash
corepack enable pnpm                               # pnpm version comes from package.json
                                                   # (no write access to /usr/local/bin? add --install-directory ~/.local/bin)
brew install postgresql@16 && brew services start postgresql@16
export PATH="/opt/homebrew/opt/postgresql@16/bin:$PATH"   # add to ~/.zshrc
```

One-time setup:

```bash
make install
psql -d postgres -c "CREATE ROLE geo LOGIN PASSWORD 'geo_dev_password'" \
  -c "CREATE DATABASE geo OWNER geo" -c "CREATE DATABASE geo_test OWNER geo"
make migrate                                       # GEO_DATABASE_URL defaults to geo:geo_dev_password@127.0.0.1/geo
make storage-up                                    # local S3 storage (SeaweedFS, Docker) for photos and tests
make admin EMAIL=you@example.com NAME="Your Name"  # prompts for the password
make seed-demo                                     # optional: demo hospitals + one user per field/viewer role
uvx pre-commit install                             # git hooks: format, lint, types on every commit
pnpm exec playwright install chromium              # browser for `make e2e`
```

Run (one terminal each):

```bash
cd services/api && GEO_REFRESH_COOKIE_SECURE=false uv run uvicorn app.main:create_app --factory --reload   # http://127.0.0.1:8000/docs
cd services/vision && uv run uvicorn app.main:create_app --factory --reload --port 8100
pnpm --filter @geo/admin-web dev                    # http://localhost:5173 (proxies /api)
pnpm --filter @geo/field-web dev                    # http://localhost:5174
```

Ports already taken? Run the API on another port and point the dev servers at it, and allow the new
web origin in the API:

```bash
cd services/api && GEO_REFRESH_COOKIE_SECURE=false \
  GEO_CORS_ORIGINS='["http://localhost:5175","http://localhost:5174"]' \
  uv run uvicorn app.main:create_app --factory --port 8010
GEO_API_PROXY=http://127.0.0.1:8010 pnpm --filter @geo/admin-web exec vite --port 5175
GEO_API_PROXY=http://127.0.0.1:8010 pnpm --filter @geo/field-web dev
```

**Homebrew PostgreSQL:** the API tests wipe tables with a superuser connection that defaults to the
`postgres` role, which Homebrew doesn't create (its superuser is your macOS user). Set it when running
the tests: `GEO_TEST_ADMIN_DSN="postgresql://$USER@127.0.0.1:5432/geo_test" make test`.

## Quality gates

```bash
make test        # API + vision: ruff format/lint, mypy --strict, pytest (coverage >= 90%)
                 # web: prettier, eslint (strict type-aware), tsc, vitest
make build       # production bundles
make lint        # lint only (ruff + eslint), no tests
pnpm format      # auto-fix formatting (prettier); `uv run ruff format .` in a Python service
E2E_ADMIN_PASSWORD=... make e2e   # Playwright against `make up`

# e2e against the local dev servers instead of Docker (the two gateway-header tests need nginx, so skip them)
E2E_ADMIN_URL=http://localhost:5173 E2E_FIELD_URL=http://localhost:5174 \
E2E_ADMIN_EMAIL=you@example.com E2E_ADMIN_PASSWORD=... \
  pnpm exec playwright test --grep-invert "headers|grants camera"
```

The Docker stack builds both web apps inside the gateway image: give Docker Desktop / Rancher Desktop
at least 4 GB of memory, or the build stalls or the Docker daemon crashes.

CI (`.github/workflows/ci.yml`) runs all of the above plus `pip-audit`, `pnpm audit`, `alembic check`
(model/migration drift) and a check that the generated API client is up to date.

After changing any API schema run `make openapi` to regenerate `packages/api-client`.

## Conventions

- **Errors**: every API error, including unexpected 500s, is
  `{"error": {"code", "message", "request_id", "details?"}}`.
- **Logging**: JSON lines on stdout with `request_id` (propagated gateway → API → vision). Never log
  passwords, tokens or full request bodies.
- **Auth**: access token in memory only; refresh token in an httpOnly, Secure, SameSite=Strict cookie,
  rotated on every use with reuse detection (60 s grace for lost responses on weak mobile networks).
  Accounts lock after 5 failed logins, with the same response as a wrong password (no account
  enumeration); the gateway also rate limits `/auth/login`.
- **Database**: Alembic migrations only. The running API uses a role without DDL rights; the audit log
  is append-only, enforced by a database trigger.
- **Audit**: every state-changing action writes an `audit_log` row in the same transaction.
