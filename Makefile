.PHONY: help install up backend-up frontend-up down logs storage-up storage-down api-test vision-test web-test test lint build openapi migrate admin seed-demo e2e tools tiles check-gateway security-scan local-up local-down guides

help: ## Show available commands
	@grep -E '^[a-zA-Z0-9_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-14s %s\n", $$1, $$2}'

install: ## Install all dependencies (Python via uv, JS via pnpm)
	cd services/api && uv sync
	cd services/vision && uv sync
	pnpm install

BACKEND = docker compose -f infra/backend.compose.yml --env-file infra/.env
FRONTEND = docker compose -f infra/frontend.compose.yml --env-file infra/.env

up: ## Start both services in Docker: backend first, then frontend (admin :8080, field :8081)
	$(BACKEND) up -d --build --wait
	$(FRONTEND) up -d --build

backend-up: ## Start (or rebuild) only the backend service (API gateway on 127.0.0.1:8090)
	$(BACKEND) up -d --build --wait

frontend-up: ## Start (or rebuild) only the frontend service (needs the backend running)
	$(FRONTEND) up -d --build

down: ## Stop both services (frontend first)
	$(FRONTEND) down
	$(BACKEND) down

logs: ## Follow logs from both services
	$(BACKEND) logs -f & $(FRONTEND) logs -f; wait

# Local object storage for development and tests (SeaweedFS, S3 API on 127.0.0.1:8333). Uses the
# API's development credentials, which the API refuses in staging/production.
SEAWEEDFS_IMAGE := chrislusf/seaweedfs:4.50
storage-up: ## Start local S3-compatible storage (SeaweedFS) for dev and tests
	@docker start geo-s3-dev >/dev/null 2>&1 || docker run -d --name geo-s3-dev --restart unless-stopped \
	  -p 127.0.0.1:8333:8333 -v geo-s3-dev-data:/data \
	  -e AWS_ACCESS_KEY_ID=local-dev-s3-key -e AWS_SECRET_ACCESS_KEY=local-dev-s3-secret-change-me-0123456789 \
	  $(SEAWEEDFS_IMAGE) server -dir=/data -s3 -s3.port=8333 -master.volumeSizeLimitMB=256 -master.telemetry=false
	cd services/api && uv run python -m app.cli init-storage

local-up: ## Native dev services without Docker: SeaweedFS (S3 :8333) + Mailpit (:1025/:8025)
	./scripts/local-services.sh start

local-down: ## Stop the native dev services (data kept in .local-data/)
	./scripts/local-services.sh stop

storage-down: ## Stop local storage (data is kept in the geo-s3-dev-data volume)
	docker stop geo-s3-dev

migrate: ## Apply database migrations (local dev database)
	cd services/api && uv run alembic upgrade head

admin: ## Create an admin user: make admin EMAIL=you@example.com NAME="Your Name"
	cd services/api && uv run python -m app.cli create-admin --email "$(EMAIL)" --name "$(NAME)"

seed-demo: ## Demo hospitals + one account per field/viewer role (not in production; GEO_DEMO_PASSWORD or prompt)
	cd services/api && uv run python -m app.cli seed-demo

api-test: ## API: format check, lint, types, tests with coverage
	cd services/api && uv run ruff format --check . && uv run ruff check . && uv run mypy app && uv run pytest --cov

vision-test: ## Vision service: format check, lint, types, tests
	cd services/vision && uv run ruff format --check . && uv run ruff check . && uv run mypy app && uv run pytest --cov

web-test: ## Web: format check, lint, types, unit tests
	pnpm format:check && pnpm lint && pnpm typecheck && pnpm test

test: api-test vision-test web-test ## Run every check

lint: ## Lint only (ruff + eslint), no tests
	cd services/api && uv run ruff check .
	cd services/vision && uv run ruff check .
	pnpm lint

build: ## Production build of both web apps
	pnpm build

openapi: ## Regenerate the OpenAPI spec and typed client after API changes
	./scripts/export-openapi.sh

e2e: ## Browser end-to-end tests against a running stack (make up first)
	pnpm e2e

tools: ## Download the pmtiles CLI into tools/ (checksum-verified, git-ignored)
	./scripts/get-pmtiles.sh

tiles: ## Build the basemap tiles (default Maharashtra z14; TILES_AREA=india TILES_MAXZOOM=15 for production)
	./scripts/build-tiles.sh

security-scan: ## Secrets (gitleaks) + image vulnerabilities (Trivy); tools are downloaded into tools/
	./scripts/security-scan.sh

check-gateway: ## Validate both gateways' nginx config in HTTP and TLS modes (needs the built images)
	./scripts/check-gateway.sh


guides: ## Help screenshots + PDF guides from a clean demo database (needs vision :8100 + make local-up)
	./scripts/guides.sh
