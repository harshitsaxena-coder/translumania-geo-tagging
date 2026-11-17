# Geo Tagging — Technical Guide

The single reference for how the system works, why it is built this way, and how to run, test and
operate it. Companion documents in this folder:

| Document | Purpose |
|---|---|
| `PRODUCTION_PLAN.md` | Scope of Work analysis, gap analysis vs POC, label-reading design, fallback flow, timeline |
| `TASKS.md` | Full task breakdown (E0–E16), estimates, dependencies, week plan |
| `progress.md` | What is done, how it was verified, what is next |
| `progress-board.json` | Task-by-task status; source of truth for the live progress board (section 15) |
| `deployment.md` | Production checklist and release procedure |
| `WORKLOG.md` | Living context: current state, decisions, every request and change (read first) |
| `MANUAL_TESTING.md` | Step-by-step manual tests for the owner |
| `nfc-tag-writing.md` | Tag domain recommendation, writing + mandatory locking of NFC tags, test checklist |
| `notifications.md` | Alert email/SMS: how it works, Mailpit locally, production SMTP and SMS gateway setup, troubleshooting |
| `security-checklist.md` | OWASP ASVS 5.0 Level 1 self-review: status and evidence per area, open client items |
| `maps.md` | Google Maps (primary) + OpenStreetMap fallback: Google Cloud setup to stay free, where the key goes, CSP, privacy |
| `staging.md` | Staging server: what to request, one-time setup, the auto-deploy workflow, operating it |
| `client/` | Documents for the client: UAT checklist, infrastructure request, network decision, workshop sign-off, open questions |

Status of this guide: kept current through **Sprint 5** (all features built; hardening done;
staging kit ready). Sections marked *(planned)* describe agreed designs not built yet.

---

## 1. Use case

**Client:** Translumania · **Scope:** Phase 1, 350 NFC tags on IVL (intravascular lithotripsy) consoles
installed in hospitals across India.

**Problem:** the client needs a trustworthy, auditable record of where each console is, what condition
it is in, and proof that field staff actually visited it.

**How it works:**

1. Every console gets an NFC tag holding a unique, unguessable URL.
2. A **sales person** taps the tag on installation → the field web app opens → they photograph the
   label (serial is read from its barcode, REF/date by OCR), GPS is captured, the console is
   **registered** and becomes *Pending verification*.
3. A **service engineer** taps the tag on every visit → takes a mandatory fresh photo, GPS is captured,
   they record floor / room / exact location / condition → the backend **validates** the visit
   (100 m geo-fence, data and image checks).
4. Anything that doesn't pass becomes an **alert** (location mismatch, data mismatch, image issue,
   multiple anomalies). Nothing on the asset record changes until an **administrator** resolves it.
5. **Administrators** and **client viewers** use the admin dashboard: asset list and detail,
   map, alerts inbox, visit history, audit trail, exports.

**Roles**

| Role | App | Can do |
|---|---|---|
| `SALES` | Field app | Register new consoles |
| `ENGINEER` | Field app | Verify consoles on visits |
| `ADMIN` | Admin dashboard | Everything, incl. user management and resolving alerts |
| `VIEWER` | Admin dashboard | Read-only (client stakeholders) |

---

## 2. Architecture

```
 Phone (NFC tap) ──► https://geotag.<domain>/t/<token>
 Browser (admin) ──► https://admin.geotag.<domain>
                          │
                 ┌────────▼─────────┐  TLS, security headers, rate limits,
                 │  gateway (nginx) │  serves both SPAs, proxies /api
                 └───┬──────────┬───┘
         static SPAs │          │ /api/*
                     │   ┌──────▼───────┐        ┌────────────────┐
                     │   │  api (FastAPI)├──────►│ vision (FastAPI)│ internal only
                     │   └──────┬───────┘        └────────────────┘
                     │          │
                     │   ┌──────▼───────┐   ┌───────────────────────┐
                     │   │ PostgreSQL 16 │   │ S3-compatible storage │ SeaweedFS (E6)
                     │   └──────────────┘   └───────────────────────┘
```

- Only the **gateway** is reachable from outside. `api`, `vision` and `postgres` are on a private network.
- The **API is stateless** (sessions are tokens + DB rows), so it scales by adding replicas.
- The **vision service** is separate because its ML libraries are heavy and CPU-bound; it scales
  independently and never touches the database.
- Every request carries an `X-Request-ID` from the gateway through the API to the vision service and
  into every log line, so one user action can be traced end to end.

---

## 3. Technology stack

### Backend
| Component | Choice (version) | Why |
|---|---|---|
| Language | Python 3.12 (3.13 compatible) | Team familiarity (POC), strong ML/OCR ecosystem |
| Web framework | FastAPI 0.16x | Async, typed, automatic OpenAPI → typed frontend client |
| ORM / DB driver | SQLAlchemy 2.1 (async) + asyncpg | Mature, typed; asyncpg is the fastest Python Postgres driver |
| Migrations | Alembic | Versioned, reviewable schema changes; drift check in CI |
| Validation | Pydantic v2 | Request/response schemas, settings |
| Passwords | argon2-cffi (Argon2id) | Current OWASP recommendation |
| Tokens | PyJWT (HS256, pinned algorithm) | Short-lived access tokens |
| Server | Uvicorn (uvloop, httptools) | High-performance ASGI |
| Packaging | uv 0.11 | Fast, reproducible lockfile (`uv.lock`) |
| Database | PostgreSQL 16 | Reliability, JSONB, partial indexes, triggers |

### Vision service (E5)
| Component | Choice | Why |
|---|---|---|
| Barcode | zxing-cpp | Exact serial from the label's DataMatrix (tested 4/4 on real consoles) |
| OCR | RapidOCR (PaddleOCR models on ONNX Runtime) | Read REF + mfg date; 4/4 correct on real labels; self-hosted, no per-call cost |
| Image quality | OpenCV (Laplacian blur), perceptual hash (DCT), Pillow | Blur, brightness and duplicate-photo detection |
| Runtime | ONNX Runtime 1.31 (CPU), RapidOCR 3.10 with bundled PP-OCRv6 small det/rec + mobile cls models | No GPU, no downloads, telemetry disabled |

All open source: zxing-cpp / zxing-wasm (Apache-2.0 / MIT), RapidOCR and PaddleOCR models (Apache-2.0),
ONNX Runtime (MIT), OpenCV (Apache-2.0), Pillow (MIT-CMU).

### Frontend
| Component | Choice (version) | Why |
|---|---|---|
| Framework | React 19.3 | Team familiarity, ecosystem |
| Build | Vite 7.3 (pinned workspace-wide) | Fast builds; same version for app builds and tests |
| Language | TypeScript 5.9, strict | Type safety end to end with the generated API client |
| Routing | React Router 7 | Data routers, lazy routes |
| Admin UI kit | Ant Design 6 | Production-grade tables, forms, drawers out of the box |
| Field UI | Plain CSS, no UI kit | Small bundle and fast load on phones over mobile data |
| Server state | TanStack Query 5 | Caching, deduped requests, pagination without flicker |
| API client | openapi-typescript + openapi-fetch | Types generated from the API spec; compile errors on contract drift |
| Fonts | Inter (body) + Plus Jakarta Sans (headings), self-hosted via Fontsource (OFL) | Allowed by the strict CSP (no Google Fonts); the Vite builds never inline font files as `data:` URIs (`assetsInlineLimit`), which `font-src 'self'` would block |
| Maps *(planned, E13)* | Leaflet + Protomaps PMTiles + Nominatim | Open source, self-hosted, no API keys or quotas |

**Visual design (approved R27, design canvas https://claude.ai/artifact/GPNLFZCCTf2Gq264kZzUvs):**
navy `#0A1628` + teal `#00BFA5` (teal text `#0B5B53` for contrast), one product mark in both apps
(teal tile, navy pin with NFC waves). Field app: tokens and components in `apps/field-web/src/styles.css`;
shared pieces in `src/pages/common/` (`Shell` header with step progress, `ResultScreen` status banner,
`ListCard`, `ConsolePhoto`, `ConditionChoices`, inline SVG icons); targets ≥ 48 px, body ≥ 16 px,
status always icon + word + colour; split sign-in on wide screens, framed app column ≥ 768 px.
Admin: Ant Design theme in `apps/admin-web/src/theme.ts` (navy sidebar, dark menu with teal
selection, 64 px table rows), split sign-in, Overview tiles from existing endpoints (tag totals by
status; active sales/engineer totals for admins) until the statistics API (E12-1).

### Tooling & infrastructure
| Area | Choice |
|---|---|
| Monorepo | pnpm 10 workspaces (JS) + one uv project per Python service |
| Python quality | ruff (lint + format), mypy `--strict`, pytest + coverage (≥ 90% gate), pip-audit |
| JS quality | ESLint 9 `strictTypeChecked`, Prettier, Vitest 4 + Testing Library, pnpm audit |
| Browser tests | Playwright (desktop Chrome + Pixel 7 mobile profiles) |
| Containers | Docker multi-stage builds, non-root users, read-only filesystems, `cap_drop: ALL` |
| Gateway | nginx (unprivileged image) |
| CI | GitHub Actions (`.github/workflows/ci.yml`) |

---

## 4. Repository structure

```
geo-tagging/
├── apps/
│   ├── admin-web/            React + Ant Design dashboard
│   │   └── src/{auth,layout,lib,pages,test}/, routes.tsx, App.tsx, theme.ts
│   └── field-web/            React mobile field app (plain CSS)
│       └── src/{auth,lib,pages,test}/, routes.tsx, App.tsx
├── packages/
│   ├── api-client/           openapi.json → schema.d.ts, typed client + session logic
│   ├── react-session/        <ApiProvider>, useGeo(), useSession()
│   └── ui/                   design tokens, role/status labels, date formatters
├── services/
│   ├── api/
│   │   ├── app/core/         config, db, security, errors, logging, middleware, deps
│   │   ├── app/models/       SQLAlchemy models (entities.py) + enums
│   │   ├── app/modules/      auth/, users/, audit/, health/  (next: tags, assets, visits, alerts…)
│   │   ├── app/cli.py        operational commands (create-admin, seed-demo)
│   │   ├── migrations/       Alembic revisions
│   │   └── tests/            pytest against real PostgreSQL
│   └── vision/               internal service (app/main.py, tests/)
├── infra/
│   ├── backend.compose.yml   backend service: API, migrate, vision, Postgres, SeaweedFS, API gateway
│   ├── frontend.compose.yml  frontend service: web server with both apps (forwards /api to the backend)
│   ├── *.tls.yml, *.images.yml  HTTPS and "run CI-built images" overrides for each service
│   ├── nginx/                both gateways: nginx.conf + Dockerfile (web), api-gateway.conf +
│   │                         Dockerfile.api (backend), shared snippets
│   ├── postgres/init/        creates geo_owner / geo_app roles with least privilege
│   └── .env.example          every required variable
├── e2e/                      Playwright specs (admin.spec.ts, field.spec.ts)
├── scripts/export-openapi.sh regenerate OpenAPI spec + TS client
├── docs/                     this guide and the plan documents
├── Makefile                  common commands
└── CLAUDE.md                 contributor rules
```

---

## 5. Data model

All timestamps are `TIMESTAMPTZ` (UTC). Primary keys are UUIDs (except `audit_log`). Enums are stored
as `VARCHAR` + `CHECK` constraint so new values need only a simple migration.

| Table | Purpose | Key columns / rules |
|---|---|---|
| `users` | Accounts | `email` (unique, case-insensitive), `role`, `is_active`, `password_hash` (Argon2id), `failed_login_count`, `locked_until`, `password_changed_at` |
| `refresh_tokens` | Login sessions | stored as **SHA-256 hash only**; `family_id` links a rotation chain; `revoked_at`, `expires_at` |
| `hospitals` | Hospital master | unique (name, city) case-insensitive; optional lat/lng (range-checked); `status` ACTIVE / PENDING_REVIEW (added by field staff), `created_by_id` |
| `assets` | One per console | `serial_number` unique; `status` (PENDING_VERIFICATION / VERIFIED / NEEDS_REVIEW / EXCEPTION / RETIRED); baseline GPS; `geofence_radius_m` (10–5000, null = default 100); floor/room/exact location/condition |
| `nfc_tags` | Physical tags | `code` (TG-0001…, from sequence `nfc_tag_code_seq`); URL token stored **hashed** (SHA-256); `status` UNASSIGNED / ACTIVE / REVOKED; at most one ACTIVE tag per asset (partial unique index); `revoke_reason`, `replaced_by_id` |
| `visits` | Every registration/verification (`client_submission_id` unique: idempotent submits) | type, `entry_method` (NFC / LABEL_SCAN / MANUAL; manual requires a reason), GPS + accuracy + distance, mapping fields, OCR raw/extracted/corrected, per-rule `validation` JSON, `status` |
| `visit_images` | Photos | created when an upload completes (`visit_id` NULL = pending, attached by E8/E9); `kind` VISIT_PHOTO / LABEL_PHOTO, `uploaded_by_id`, storage key, size, SHA-256, perceptual hash (signed BIGINT), blur score, brightness, width/height, EXIF time, `checks` (results + raw report + thresholds used) |
| `alerts` | Problems for an administrator (E11) | type (LOCATION_MISMATCH, DATA_MISMATCH, IMAGE_ISSUE, MULTIPLE_ANOMALIES, OVERDUE_VISIT, TAG_REPLACEMENT, CONDITION_REPORTED), severity (REVIEW / EXCEPTION), status (OPEN / ACKNOWLEDGED / RESOLVED / DISMISSED); `details.occurrences` (latest 20) and `count`; resolution note required to close; one open alert per `dedupe_key` (`<TYPE>:<asset>`, or `MULTIPLE_ANOMALIES:user:<id>`) |
| `notifications` | Alert email/SMS outbox (E11-11) | channel (EMAIL / SMS), recipient, subject, body, status (PENDING / SENT / FAILED), attempts, `next_attempt_at`, `last_error`, `sent_at`; written in the alert's transaction; see `docs/notifications.md` |
| `audit_log` | Who changed what | actor, action, entity, before/after JSON, IP, request ID. **Append-only: a trigger blocks UPDATE, DELETE and TRUNCATE** |
| `geocode_cache` | Address lookups (E13-2) | `query_key` (SHA-256 of the tidied, lower-cased query), query, found, lat/lng, display name, created_at; misses are cached too so a failed address is not asked twice |
| `app_settings` | Tunable business rules | seeded: geofence 100 m, blur ≥ 60, duplicate distance 6, anomalies (window 7 days, 2 manual entries, 3 exceptions), overdue 60 days, allowed REF models 825D / 825Dx. Optional key `notifications` (email/SMS triggers) |

Indexes target the dashboard's hot queries: latest visits per asset (`asset_id, created_at DESC`),
open alerts by recency, assets by status/hospital, audit trail per entity.

---

## 6. API reference (implemented)

Base path `/api/v1`. Interactive docs at `http://127.0.0.1:8000/docs` in local/test only (disabled in
staging/production).

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/healthz` | – | Liveness (process up) |
| GET | `/readyz` | – | Readiness (DB reachable, 2 s timeout) → 200 or 503 |
| POST | `/api/v1/auth/login` | – | Email + password (+ optional `remember`, default true) → access token (body) + refresh cookie |
| POST | `/api/v1/auth/refresh` | cookie | Rotate refresh token, new access token |
| POST | `/api/v1/auth/logout` | cookie | Revoke the session family, clear cookie (204) |
| GET | `/api/v1/auth/me` | Bearer | Current user |
| POST | `/api/v1/auth/change-password` | Bearer | Change own password; signs out all other sessions |
| GET | `/api/v1/users?q=&role=&active=&limit=&offset=` | ADMIN | Search/filter/paginate users (limit ≤ 100) |
| POST | `/api/v1/users` | ADMIN | Create user (201) |
| GET | `/api/v1/users/{id}` | ADMIN | Get user |
| PATCH | `/api/v1/users/{id}` | ADMIN | Update name/mobile/role/region/active (cannot deactivate or demote self) |
| POST | `/api/v1/users/{id}/reset-password` | ADMIN | Set password, unlock, revoke sessions (204) |
| POST | `/api/v1/uploads` | SALES, ENGINEER | `{kind: VISIT_PHOTO\|LABEL_PHOTO, content_type: image/jpeg\|png\|webp, size_bytes}` → `{key, upload_url, method: PUT, headers, expires_at, ticket}`. PUT the file to `upload_url` with exactly those headers within 5 min; storage rejects any other size/type/key. The key is chosen by the server |
| POST | `/api/v1/uploads/complete` | SALES, ENGINEER | `{ticket}` after the PUT: verifies the object (size/type must match the ticket), runs vision quality, flags blur / brightness / duplicates against `app_settings.image_quality`, stores a pending image, audits `image.uploaded`. Returns `checks` + plain-language `warnings` (the app asks for a retake). Idempotent (safe to retry). Errors: `invalid_ticket` 422, `upload_not_found` 409, `upload_mismatch` 422, `invalid_image` 422, `vision_unavailable` 503 (retry with the same ticket) |
| GET | `/api/v1/hospitals?q=&lat=&lng=&status=` | any signed-in | Picker search; with lat/lng sorted nearest first (`distance_m`, haversine in SQL). Field staff see ACTIVE + their own PENDING_REVIEW |
| POST | `/api/v1/hospitals` | SALES, ENGINEER, ADMIN | Add a hospital: field staff → `PENDING_REVIEW` (flagged for admin), admin → `ACTIVE`. Duplicate name+city → 409 `hospital_exists` with the existing hospital in `details` |
| PATCH | `/api/v1/hospitals/{id}` | ADMIN | Edit / approve (`hospital.approved` audit) |
| POST | `/api/v1/hospitals/geocode` | ADMIN | `{query}` (hospital name + address) → `{found, lat, lng, display_name, cached}` from OpenStreetMap Nominatim (E13-2): called only by the server, ≥ 1 s between requests, results incl. misses cached in `geocode_cache`; 503 `geocoder_unavailable` when off or down. Used by the hospital import (E12-12) |
| POST | `/api/v1/hospitals/import/check` | ADMIN | `{csv}` (≤ 1 MB, ≤ 2,000 rows; columns name, city required; state, pincode, address, region, latitude, longitude; other columns listed as `ignored_columns`) → per row `action` new / update / unchanged / error, `errors` (plain words), `changes`, `has_position`, line numbers; `counts`. Errors: `import_empty`, `import_columns_missing`, `import_too_many_rows` (422) (E12-12) |
| POST | `/api/v1/hospitals/import` | ADMIN | `{rows}` reviewed rows → `{created, updated, unchanged}` in one transaction. Matches name + city (case-insensitive), never renames, empty cells never erase, matched pending hospitals become ACTIVE, nothing deleted; audited per hospital (`via: import`). `import_duplicates` (422), `hospital_exists` (409, someone added one meanwhile) |
| POST | `/api/v1/registrations/prefill` | SALES, ENGINEER | `{image_id}` of a completed LABEL_PHOTO → suggested serial (barcode, OCR cross-check, `match`), REF (+ allowed `options`), mfg date, each with source/confidence. Stored on the image; repeated calls don't re-run OCR. `vision_unavailable` 503 (retry or type) |
| POST | `/api/v1/registrations` | SALES | Register a console. Tag identification (exactly one, by `entry_method`, E10-5/6): `NFC` + `tag_token`; `TAG_CODE` + `tag_code` (the printed code, typed; flag `tag_code_entry`); `MANUAL` + `manual_reason` = **no tag** (flag `registered_without_tag`, `tag: null` in the response, a tag is fitted later). Both flags raise a TAG_REPLACEMENT alert. Then, on an UNASSIGNED tag (if any): `submission_id`, label + console image ids, serial, REF, mfg date, hospital, floor/room/exact location, condition, GPS (+accuracy), `captured_at`. One transaction: asset (PENDING_VERIFICATION, GPS baseline) + tag ACTIVE + REGISTRATION visit (OCR raw / extracted / user corrections computed server-side) + photos attached + audit. Returns review `flags`. Errors: `invalid_tag_state`, `serial_already_registered`, `image_in_use`, `hospital_not_found` (409/404), 422 validation. Same `submission_id` again → same result |
| POST | `/api/v1/visits` | ENGINEER | Verification visit. Identification (exactly one, by `entry_method`): `NFC` + `tag_token` (ACTIVE tag); `TAG_CODE` + `tag_code` (ACTIVE tag found by its printed code, E10-5; always needs review, `visits.tag_id` set); `LABEL_SCAN` + `asset_id` + `label_image_id` (the server reads the label photo and compares the serial; `visits.serial_match`); `MANUAL` + `asset_id` + `manual_reason` (3–300 chars). Plus `submission_id`, a fresh VISIT_PHOTO id, floor / room / exact location, `condition`, optional `observations`, GPS (+accuracy), `captured_at`. Runs the validation engine and returns `outcome` (VERIFIED / NEEDS_REVIEW / EXCEPTION), `distance_m`, every rule result with a plain-language `message`, the console's new status. Errors: `tag_not_found` 404, `invalid_tag_state` / `asset_retired` / `image_in_use` 409, `asset_not_found` 404, `vision_unavailable` 503 (label scans), `image_not_found` 404, 422 validation. Same `submission_id` again (even concurrently) → same result; another user reusing it → 409 `submission_conflict` |
| GET | `/api/v1/consoles/by-serial/{serial}` | ENGINEER, ADMIN | Console with this serial (case, spaces and dashes ignored; retired excluded), same minimal fields as a tag tap. Unknown → 404 `console_not_found`. Audited `console.lookup`; gateway limit 30/min per IP (burst 10) on `/api/v1/consoles/` |
| POST | `/api/v1/consoles/identify` | ENGINEER, ADMIN | `{image_id}` of your own pending LABEL_PHOTO → the server reads it (vision `/v1/label`, stored on the image, never read twice) → `serial`, `serial_source` (barcode / ocr), `console` (or null). Audited |
| GET | `/api/v1/consoles/nearby?lat&lng` | ENGINEER, ADMIN | Last resort: ≤ 20 consoles whose recorded position is within 2 km, nearest first (`distance_m`), retired excluded, limited to the engineer's region (hospitals without a region included; engineers without a region see all). Audited `console.nearby` |
| GET | `/api/v1/consoles/untagged?lat&lng` | SALES, ENGINEER | Like `nearby`, but only consoles without an ACTIVE tag (registered without one, E10-6), for fitting a new tag in the field. Audited `console.nearby` (`untagged_only`) |
| POST | `/api/v1/tags/lookup` | signed in | `{code}` = the printed code as typed (`TG-0042`, `tg 42`, `42`; normalised) → same answer as `/tags/resolve` (E10-5). Unknown → 404 `tag_not_found` (audited `tag.lookup_unknown`). Codes are sequential, so the gateway limits this to 10/min per IP (burst 5) and every visit/registration started this way is reviewed |
| POST | `/api/v1/tags/fit` | SALES, ENGINEER | `{token, asset_id}`: fit a tapped UNASSIGNED tag to a console that has no active tag (E10-6). Audited `tag.assigned` with `via: field`. `invalid_tag_state`, `asset_has_active_tag` (409), `tag_not_found` / `asset_not_found` (404). Gateway: tag_resolve zone |
| GET | `/api/v1/assets?q&status&hospital_id&region&overdue&tagged&sort&limit&offset` | ADMIN, VIEWER | Consoles (E12-2). `q` = serial, hospital or city; retired hidden unless `status=RETIRED`; `overdue=true/false` (no visit within `verification.overdue_after_days`); `tagged=false` = waiting for a tag (E10-6; also on `/assets/map` and the CSV export); `sort` = `serial`, `status`, `hospital`, `last_verified`, `last_visit`, `registered`, `alerts` (prefix `-` for descending). Rows carry hospital, floor/room, last visit/verified, `open_alerts`, `overdue`, active `tag_code` |
| GET | `/api/v1/assets/map?q&status&hospital_id&region&overdue` | ADMIN, VIEWER | Console positions for the map (E13): consoles with a recorded position matching the list filters: id, serial, status, lat/lng, overdue, open alerts, hospital name; at most 5,000 (`truncated: true` beyond) |
| GET | `/api/v1/assets/{id}` | ADMIN, VIEWER | Console detail: identity, record, recorded position, own and effective geo-fence radius, condition, registered by/at, every tag it has had, visits total |
| GET | `/api/v1/assets/{id}/visits` | ADMIN, VIEWER | History, newest first, with photos (short-lived same-origin links) |
| GET | `/api/v1/assets/{id}/audit` | ADMIN, VIEWER | Audit trail of the console (who, when, before → after) |
| PATCH | `/api/v1/assets/{id}` | ADMIN | Correct the record: `hospital_id`, `floor`, `room`, `exact_location`, `geofence_radius_m` (10–5000, null = default); only fields sent change; audited `asset.updated` (`via: admin`). Retired → 409 |
| POST | `/api/v1/assets/{id}/retire` | ADMIN | `{reason}`: status RETIRED, open alerts dismissed with "Console retired: …", audited `asset.retired`; its tag then resolves as *retired* and visits are refused |
| GET | `/api/v1/visits?status&type&entry_method&user_id&asset_id&date_from&date_to&sort` | ADMIN, VIEWER | Visits list (E12-3), newest first (`sort=created|status|distance`, `-` = descending): outcome, how identified, console, engineer, distance, problems |
| GET | `/api/v1/stats/overview` | ADMIN, VIEWER | Overview numbers (E12-1): consoles by status, verified within the overdue period (count, %), overdue, verification visits 7/30 days, outcomes, share without the tag, registrations (30 days), 8 recent visits |
| GET | `/api/v1/stats/engineers?days=30` | ADMIN, VIEWER | Per active engineer: visits, verified, needs review, exceptions, without tag, last visit (busiest first) |
| GET | `/api/v1/exports/consoles.csv` (same filters + `sort` as `/assets`), `/visits.csv` (as `/visits`), `/alerts.csv` (as `/alerts`) | ADMIN, VIEWER | CSV download of every row the list's filters match (E12-4): UTF-8 with BOM (Excel), times in IST, cells starting `= + - @` prefixed with `'` (no formula injection), no phone numbers or emails. Counted first: over 100,000 rows → 422 `export_too_large`. Streamed in 1,000-row batches. Audited (`export.<list>`, row count + filters); header `X-Export-Rows` |
| GET | `/api/v1/settings` | ADMIN | Business rules in force (stored value, else built-in default): geofence, location, photos, anomalies, verification, console_models, notifications; `changes` = last change per section (who, when) (E12-11) |
| PUT | `/api/v1/settings` | ADMIN | Any of those sections, each sent whole; ranges validated (e.g. allowed distance 10–5,000 m, overdue 1–730 days, brightness min < max); applies to the next upload/visit/registration; audited `settings.updated` per changed key (old → new). Section `retention` (E14-6): `notifications_days` 7–3650 (default 90), `sessions_days` 1–365 (default 30) |
| GET | `/api/v1/settings/extra-fields?form=registration\|verification` | any signed-in user | The active extra questions for that form (E12-15), for the field apps. Definitions are the Settings section `extra_fields` (≤ 15: `key`, `label`, `type` text/number/yes_no/choice, `where`, `required`, `active`, `options`, `min`/`max`). Registration and visit bodies take `extra: {key: value}` (checked: unknown/inactive keys, types, ranges, required → 422 with `extra.<key>` details); answers are stored in `assets.extra` / `visits.extra`, returned labelled as `extra` on console detail and visit rows, and as one CSV column per question |
| GET | `/api/v1/alerts?status&open_only&type&severity&asset_id&assignee_id&q&limit&offset` | ADMIN, VIEWER | Alerts, exceptions first then most recently updated. Default: open (OPEN + ACKNOWLEDGED) only; `status=RESOLVED` etc. or `open_only=false` for all. `q` searches serial, title, message. Items: type, severity, status, title, message, console (serial, hospital), engineer (per-engineer alerts), assignee, `occurrences` |
| GET | `/api/v1/alerts/summary` | ADMIN, VIEWER | `{open, exceptions}` for the sidebar badge / Overview tile |
| GET | `/api/v1/alerts/{id}` | ADMIN, VIEWER | Detail with evidence: the visit (engineer, time, how identified, GPS, distance, floor/room/location, condition, observations, every rule result, photos as short-lived same-origin links), the console's current record, `details.occurrences`, resolution, and `actions` the caller can take now (empty for viewers / closed alerts) |
| POST | `/api/v1/alerts/{id}/acknowledge` | ADMIN | OPEN → ACKNOWLEDGED (audited) |
| POST | `/api/v1/alerts/{id}/assign` | ADMIN | `{assignee_id}` (active admin) or `null` to unassign |
| POST | `/api/v1/alerts/{id}/resolve` | ADMIN | `{note (3–1000), action: none / accept_change / approve_relocation}`. `accept_change` (DATA_MISMATCH from a floor/room change) writes the visit's floor/room to the console; `approve_relocation` (LOCATION_MISMATCH) sets the console's recorded position to the visit's GPS. Both audited as `asset.updated` (via alert). Errors: `alert_closed`, `action_not_available` (409) |
| POST | `/api/v1/alerts/{id}/dismiss` | ADMIN | `{note}`: false alarm |
| POST | `/api/v1/tags/batches` | ADMIN | `{count: 1–500}` → new UNASSIGNED tags with `code` and `url`. **The URLs (secret tokens) are returned only in this response**; `test_tags: true` outside production |
| POST | `/api/v1/tags/resolve` | any signed-in user | `{token}` in the **body** (never the path) → `tag`, minimal `asset`, `next_action` (`register` / `verify` / `none`), `outcome`, `message`. Unknown token → 404 `tag_not_found`. Every call is audited (`tag.resolved` / `tag.resolve_unknown`). Gateway limit 30/min per IP |
| GET | `/api/v1/tags?status=&q=&limit=&offset=` | ADMIN, VIEWER | Tags with their console (serial, hospital); `q` matches code or serial |
| GET | `/api/v1/tags/{id}` | ADMIN, VIEWER | One tag, incl. `revoke_reason`, `replaced_by_id` |
| POST | `/api/v1/tags/{id}/assign` | ADMIN | `{asset_id}`: bind an UNASSIGNED tag (corrections; normally done by registration, E8) |
| POST | `/api/v1/tags/{id}/revoke` | ADMIN | `{reason}` (3–300 chars): final; the console link is kept for history |
| POST | `/api/v1/tags/{id}/replace` | ADMIN | `{new_tag_id, reason}`: old ACTIVE → REVOKED, new UNASSIGNED → ACTIVE on the same console, one transaction; returns the new tag |

**Field app tag landing (`/t/:token`):** checks the link format locally, then calls resolve once
per tap and shows: *New tag* → Register (sales), *Verify console* with the console card (engineer),
*Already registered*, *Not registered yet*, *Console retired*, *Tag no longer in use*, *Tag not
recognised*, *No connection* (retry) or *Too many taps*. Register/verify open `/t/:token/register`
and `/t/:token/verify` (registration E8, verification E9).

**Field capture components (E7, `apps/field-web/src/capture/`):**
- `useGeolocation`: watches the position, keeps the most accurate reading, stops at 25 m accuracy or
  after 20 s (status `ready` / `weak`), and reports `denied`, `unavailable`, `insecure` (needs HTTPS),
  `unsupported`, with retry. `GpsStatus` shows it in plain language.
- `CameraCapture`: **live camera only** (rear camera, no gallery / file picker), downscales to 1600 px
  JPEG (q 0.85), on-device blur score using the server's method and threshold (60) → "Retake" / "Use
  anyway"; `capturedAt` = shutter time (canvas photos carry no EXIF). Optional live DataMatrix scan.
- `barcode.ts`: zxing-wasm 3.1.6 (zxing-cpp in WebAssembly, MIT); the `.wasm` is bundled and served
  from our origin (CSP `connect-src 'self'`, no CDN), loaded lazily; each frame tried at 1280 and
  800 px (multi-scale). The labels' DataMatrix holds the serial as plain text.
- `uploadPhoto` (`@geo/api-client`): slot → PUT with progress (XHR) → complete; retries network
  errors/5xx with back-off (1 s, 3 s, 8 s), one fresh slot on an expired URL (403), retries
  completion on 503.
- `drafts.ts`: IndexedDB drafts (photos as ArrayBuffer + type; never tokens), purged after 7 days.
- **"Check camera & GPS"** screen (`/check`, linked from Home): location, live barcode read, test
  photo with sharpness, test upload through the real pipeline.

**Sales registration (`/t/:token/register`, E8):** label photo (live barcode scan) → *Check
details* (pre-filled serial / REF / date with source chips *Barcode*, *Read from label*, *Typed*,
*Edited*; REF from the allowed list or *Other…*) → hospital (nearest first; *add it* if missing) →
floor / room / exact location / condition → console photo → review (needs a GPS fix) → *Register*.
Progress is saved in an IndexedDB draft after every change (resumes after reload, photos are not
re-uploaded); the submission ID is reused on retry. Review flags shown after registering:
`gps_weak` (> 50 m), `ref_not_allowed`, `hospital_pending_review`, `serial_barcode_ocr_mismatch`,
`serial_corrected`, photo blurry / exposure / duplicate. Alerts from these come with E11.

**Engineer verification (`/t/:token/verify`, E9):** console photo (live camera; a clean photo moves on
by itself, one with warnings offers *Retake* / *Continue*) → *Check details*, pre-filled from the
console's record with a "· was: …" marker on anything changed (floor/room changes show that an
administrator will confirm them); condition is chosen again every visit ("last time: Good"),
observations optional → *Review* (summary, list of changes, needs a GPS fix) → *Submit
verification* → result screen *Verified* / *Needs review* / *Exception* with the reasons in plain
words and the distance from the recorded position. Draft saved after every change; the submission ID
is reused on retry; if the photo is gone (cleaned up / already used) the app returns to the photo step.

**"Tag not working?" fallback (`/scan`, E10):** engineers only (sales are told registration needs a
working tag); linked from Home and from the *Tag not recognised* / *Tag no longer in use* screens.
Tips → **Scan the console label** (label photo uploaded → `POST /consoles/identify`; if the server
can't read it but the phone's live scanner did, `GET /consoles/by-serial` with the phone's reading)
→ *Is this the console?* → the same verification steps (`VerifyFlow`, shared with tag taps) →
result. Last resort: **Choose a nearby console** (GPS → `GET /consoles/nearby`, pick one, reason
required: Tag damaged / Tag missing / Label unreadable / Other + text). Drafts are kept per console
(`verify:asset:<id>`); tag tokens are never stored on the phone.

**Tag-less fallbacks (E10-5, E10-6).** Each tag has a printed code (TG-0001…) next to it; the secret
token is never printed.
- **Type the tag code** (`/code`): Home → *Tag not working?* (sales go straight here; engineers via
  `/scan`). `POST /tags/lookup` → the usual tag screen → `/code/:code/register` or
  `/code/:code/verify`, sent as `entry_method: TAG_CODE`. Always reviewed by an administrator
  (TAG_REPLACEMENT alert); the console photo hint asks for the tag and its code to be visible.
- **Register without a tag** (`/register/no-tag`, sales only): the usual registration with a
  required reason; `entry_method: MANUAL`, no tag, alert *Fit a tag to this console*. The console
  then shows **To fit** in the dashboard (filter *Waiting for a tag*) with a **Fit a tag** button
  (`POST /tags/{id}/assign`). In the field, tapping a new tag offers **Fit this tag to a console
  that has no tag** (`/t/:token/fit`: GPS → `GET /consoles/untagged` → `POST /tags/fit`).
- Migration `0009` adds `TAG_CODE` to the `visits.entry_method` check.

**Validation engine (E11-1/3/5/6, `app/modules/validation/rules.py`):** pure functions, one per rule,
each returning `pass` / `warn` / `fail` + an engineer-facing message + details (stored on
`visits.validation` for the dashboard; the API response carries rule, result and message only).
Outcome: any `fail` → EXCEPTION, else any `warn` → NEEDS_REVIEW, else VERIFIED; the console's status
follows the latest visit.

| Rule | pass | warn (needs review) | fail (exception) |
|---|---|---|---|
| `geo_fence` | distance + accuracy ≤ radius | circle straddles the fence (uncertain), or no baseline | distance − accuracy > radius |
| `gps_accuracy` | ≤ 50 m | > 50 m | — |
| `photo_reused` | new photo | — | exact or near duplicate of any earlier upload |
| `photo_quality` | sharp, well exposed | blurry / too dark / too bright | — |
| `photo_freshness` | uploaded ≤ 30 min before submit | older | — |
| `location_change` | floor and room same (case/space-insensitive) | changed: the record keeps the old value until an admin accepts (E11-8) | — |
| `condition` | Good | Needs service / Damaged | — |
| `entry_method` (E10) | NFC tag used | label scan with the serial confirmed by the server (tag needs replacing), or not readable on the server; console chosen from the nearby list (reason shown) | label photo shows another console's serial |
| `manual_entries` (E10) | not a nearby pick, or under the limit | — | nearby picks in the window reach `anomalies.max_manual_entries` (2) per engineer or per console within `anomalies.window_days` (7) |

Radius = the console's `geofence_radius_m`, else `geofence.default_radius_m` (100). Thresholds from
`app_settings`: `location.weak_accuracy_m` (50), `image_quality.max_photo_age_min` (30), defaults
used when unset. On VERIFIED the visit sets `last_verified_at` and may update the free-text exact
location (audited `asset.updated`). Audit: `visit.created` (outcome, problem rules, distance) and
`asset.status_changed`; log line `visit recorded` (ids, outcome, problem rules; no GPS, no text).

**Alerts (E11-7, E11-8, E11-10; `app/modules/alerts/`):** raised in the visit / registration
transaction by `generation.py`; one **open** alert per console per type, repeats append an
occurrence (and raise REVIEW → EXCEPTION). New and escalated alerts are audited (`alert.created` /
`alert.escalated`) and queue notifications.

| Source | Alert type | Severity |
|---|---|---|
| `geo_fence`, `gps_accuracy` | LOCATION_MISMATCH | EXCEPTION if any rule failed, else REVIEW |
| `photo_reused`, `photo_quality`, `photo_freshness` | IMAGE_ISSUE | idem |
| `location_change`; `entry_method` fail (another console's label) | DATA_MISMATCH | idem |
| `entry_method` warn (label scan / nearby pick / typed tag code: tag not tapped) | TAG_REPLACEMENT | REVIEW |
| Registration flags `tag_code_entry`, `registered_without_tag` (E10-5/6) | TAG_REPLACEMENT | REVIEW |
| `manual_entries` fail | MULTIPLE_ANOMALIES (per console) | EXCEPTION |
| `condition` (Needs service / Damaged) | CONDITION_REPORTED | REVIEW |
| ≥ `anomalies.max_exceptions` (3) EXCEPTION visits in `window_days` (7) on a console / by an engineer | MULTIPLE_ANOMALIES (per console / per engineer) | EXCEPTION |
| Registration flags (`gps_weak` → location; `serial_corrected`, `ref_not_allowed`, `hospital_pending_review`, `serial_barcode_ocr_mismatch` → details; photo flags → photo) | as listed | REVIEW |
| No visit for `verification.overdue_after_days` (60), daily `flag-overdue` | OVERDUE_VISIT (closed automatically by the next visit) | REVIEW |

Lifecycle (`service.py`): acknowledge, assign, resolve (optionally *accept change* / *approve
relocation*), dismiss; a note is required to close. When a console's last open alert closes, a
NEEDS_REVIEW / EXCEPTION console becomes VERIFIED as of its latest visit (`asset.status_changed`).

**Admin alerts inbox (`/alerts`, E12-9):** sidebar *Alerts* with the open count (red when any
exception is open); filters (status, type, severity, search) and paging; a row or a link
`/alerts?alert=<id>` (used in the emails) opens the detail panel: severity/status, message,
actions (Accept change, Approve relocation, Resolve, Dismiss — each asks for a note — Acknowledge,
Assign to), console facts, the visit (record vs visit table with changes highlighted, every check,
photos side by side with preview). Viewers see everything without actions. Overview has an *Open
alerts* tile.

**Admin dashboard data (E12 Pass A):** *Overview* (KPIs: open alerts, consoles, verified recently
%, overdue → filtered list, visits 30 days with share without tag; status bar with links per status;
*Needs attention* = open exceptions + overdue count; recent visits; tags & staff row). *Consoles*
(`/consoles`): search, status and last-visit filters, sortable columns; filters, sort and page live
in the URL (shareable, e.g. `/consoles?overdue=true`). *Console detail* (`/consoles/:id`): cards
(console, where it is, verification), **History** (every registration/visit with outcome, engineer,
method, distance, problems, photo thumbnails) and **Audit trail**; admins: *Edit details* drawer and
*Retire* (reason required). *Visits* (`/visits`): filters (outcome, method, date range, engineer)
and an *Engineers* tab (7/30/90 days; a name filters the visits). Sorting on lists uses
`app/core/sorting.py` (`sort=field` / `-field`, allow-listed, NULLs last, stable tiebreak).

**Admin dashboard, Pass B (E12-4, E12-11, E12-12, E12-13):** *Download CSV* on Consoles, Visits and
Alerts (current filters; the browser fetches the file with the sign-in header, so no token is ever in
a link). *Settings* (`/settings`, admins): five cards (Location, Photos, Visits, Console models, Alert
emails and SMS), each saved on its own, with *Undo changes* and "last changed by". *Hospitals*
(`/hospitals`, admins): list/map, approve pending, edit (incl. PIN, coordinates in pairs);
*Import hospitals* (`/hospitals/import`): upload CSV → check → *Find positions* (address lookup, one
per second, progress + Stop) → review on the map, type missing coordinates, skip rows → import.
Every page shows a loading view, an empty view (with *Clear filters* when filters hide rows) and an
error view with *Try again* (`components/states.tsx`).

**User guidance (E7-6, E12-16, E12-17):**
- *Dashboard tours* (`apps/admin-web/src/guide/`): Ant Design `Tour` driven by `tours.ts` (welcome,
  "How to handle an alert", "Set up the system"; viewers get only what they can do). Steps point at
  `data-tour="…"` elements; `GuideProvider` opens a step's page and waits for its element. The
  welcome tour starts once per user on that device; sidebar **Help** replays tours, opens the guides
  and has a "Show tours automatically" switch (localStorage `geo.tours.auto`, also used by tests).
- *Field app* (`apps/field-web/src/pages/common/`): driver.js 1.10.2 (MIT, bundled) home tour in
  `fieldGuide.ts`; first-time tip cards (`FirstTimeTip.tsx`, `tips.tsx`) on the registration and
  verification steps; account menu: "Show me around", "Step-by-step guides", "Show tips again".
- *Help pages*: `/help` and `/help/:guide` in both apps (`pages/help/guides.ts` holds the text;
  the dashboard prints a guide as PDF). Pictures are real screenshots in `public/help/*.jpg`,
  regenerated by **`make guides`** (`scripts/guides.sh`): fresh `geo_guides` demo database (demo
  admin "Priya Mehta"), API + both apps on spare ports (8012/5185/5184), Playwright scripts in
  `guides/` (field first: registers a console, verifies it, and verifies again from 2 km to raise
  the alert the admin guide shows), PDFs in `docs/guides/`, then everything is stopped.

**Google Maps (E13-4, primary since R61):** with `VITE_GOOGLE_MAPS_API_KEY` set at build time the
dashboard maps use Google Maps (`GoogleConsoleMap.tsx`: advanced markers, clusters coloured by the
worst status, circles, Map/Satellite), falling back to the OpenStreetMap map below when there is no
key or Google fails. Setup (key restrictions, daily quota cap, Map ID) and privacy: `docs/maps.md`.

**Maps (E13, admin dashboard only):** Leaflet 1.9.4 + protomaps-leaflet 5.1.0 draw OpenStreetMap
data from one **PMTiles** file served same-origin by the gateway at `/tiles/basemap.pmtiles`
(`infra/nginx/snippets/tiles.conf`: GET/HEAD, byte ranges, 1-day cache; compose mounts
`infra/tiles` read-only). Browsers fetch only the byte ranges they need, so the CSP stays
`connect-src 'self'` and there are no API keys or third-party requests (the e2e asserts both).
Shared component `apps/admin-web/src/components/map/ConsoleMap.tsx` (lazy-loaded, ~89 KB gzip):
status-coloured dots, clustering (leaflet.markercluster), allowed-distance circles, popups built
from text (no HTML injection), fit to content, "© OpenStreetMap contributors · Protomaps" credit.
Maps: Overview (all consoles, clustered), Consoles `?view=map` (same filters as the list), Console
detail (recorded position + allowed-distance circle + latest visits), Alert panel (recorded vs visit
position). Tiles are built with `make tiles` (below); without the file, maps show markers on a blank
background.

**Notifications (E11-11):** transactional outbox + background sender; email over SMTP (Mailpit
locally, inbox http://localhost:8025), SMS through the open-source SMS Gateway for Android. Full
runbook: `docs/notifications.md`.

**Abandoned photos:** `python -m app.cli cleanup-uploads --older-than-hours 24` deletes photos never
attached to a visit (and their objects); run it hourly (cron / scheduler, see deployment.md).

**Admin "NFC tags" page (`/tags`):** list with search (code or console serial) and status filter;
VIEWER read-only. *Create tags* (admin): after creation the CSV stays on screen with *Download CSV*
and *Print labels* (a sheet of TG codes only, marked TEST outside production; never URLs or QR
codes); the dialog can't be closed until *I have saved the file* is ticked, and leaving the page
(browser or in-app) asks for confirmation. *Revoke* needs a reason; *Replace* picks an unassigned tag.

**Tag lifecycle:** UNASSIGNED → ACTIVE → REVOKED, or UNASSIGNED → REVOKED. REVOKED is final (a tag
is never reused). A console has at most one ACTIVE tag (row locks + partial unique index). Errors:
`invalid_tag_state` (409), `asset_has_active_tag` (409, use replace), `asset_retired` (409),
`tag_not_found` / `asset_not_found` (404). Audit: `tag.created`, `tag.assigned`, `tag.revoked`,
`tag.replaced` (on both tags), `tag.resolved`, `tag.resolve_unknown`.

Vision service (internal, `X-Internal-Token` required except `/healthz`): `GET /v1/ping`;
`POST /v1/quality` (raw image body, JPEG/PNG/WebP, ≤ `GEO_VISION_MAX_IMAGE_BYTES`) → `sha256`,
`size_bytes`, `format`, `width`, `height`, `blur_score` (Laplacian variance at 1000 px long side),
`brightness` (0–255), `phash` (64-bit, hex), `exif_taken_at`. Decoding checks magic bytes, caps
pixels at 40 MP (decompression bombs) and applies EXIF orientation. Raw numbers only: thresholds
live in the API's `app_settings`.

**Label reading** (`POST /v1/decode`, `/v1/ocr`, `/v1/label?allowed_ref=825D&allowed_ref=825Dx`):
- `/v1/decode`: DataMatrix → serial, retried at scales 1, 0.75, 0.5, 1.5, 2 and on a crop next to the
  "SN" symbol (the tilted label 46893 needs this).
- `/v1/ocr`: RapidOCR text boxes + fields extracted **anchored to the label layout**: REF = text right
  of the "REF" box on the same line, normalised to an allowed model (tolerates OCR confusions like
  B→8, case, spacing; unknown models are returned as `raw` with `value: null`); serial = the
  serial-shaped token right of "SN" (fallback: the box above the date); manufacturing date = a real
  YYYY-MM-DD (2010…today) in the SN box. Other numbers on the label (postcodes, "2797",
  "LBL 64325 REV A") are ignored.
- `/v1/label`: both, with the serial reconciled (E5-3): barcode = value (exact), OCR = fallback and
  cross-check (`match: true/false`); per-field confidence; timings.
- **Accuracy on the 4 real labels: 12/12 fields correct** (serial via barcode, confirmed by OCR). On 16
  degraded variants (60 % size, JPEG q40, rotated 4°, slight blur): **48/48 fields read, 48/48
  correct**. The test suite fails if any value is ever wrong (empty is acceptable, wrong is not).
- Performance: OCR ≈ 1 s per label (2 threads, laptop CPU), barcode 10–30 ms; peak ≈ 600 MB per process.
  Container: 1.5 GB, 2 CPUs (`mem_limit`/`cpus` in compose); `GEO_VISION_OCR_THREADS` (2) ×
  `GEO_VISION_OCR_CONCURRENCY` (2). Models are warmed up at startup (`GEO_VISION_WARMUP`) and at image
  build time, on a 736 px text canvas (tiny images get upscaled by the detector and are slow).

**Image checks (measured on the 4 real label photos):** sharp photos score 242–296 (threshold 60;
slightly blurred ≈30, very blurred ≈4); pHash distance between *different* consoles is 16–32 bits
despite the shared label template (duplicate threshold 6); the same photo re-saved/resized = 0,
slightly cropped = 6. Brightness limits default to 40–235. **EXIF:** photos from messaging apps and
from the app's own live camera (canvas capture) carry no EXIF, so freshness must use the app's capture
time and the upload time, not EXIF (relevant for E11 rules).

**Error format (every endpoint):**
```json
{"error": {"code": "invalid_credentials", "message": "Invalid email or password",
           "request_id": "6d08…", "details": [{"field": "email", "message": "…"}]}}
```
Common codes: `validation_error` (422), `unauthenticated` / `invalid_token` / `invalid_credentials`
(401), `forbidden` / `bad_origin` (403), `not_found` (404), `email_taken` / `conflict` (409),
`too_many_requests` (429, gateway rate limit), `internal_error` (500, no internals leaked; still
carries `request_id` and the usual security/CORS headers, so it can be traced in the logs).
Locked accounts return the same 401 `invalid_credentials` as wrong passwords (see section 7).

---

## 7. Authentication & security design

**Sessions**
- **Access token:** HS256 JWT, 15 min, carries user id, role and a *password version*. Kept **in memory
  only** in the browser (never localStorage).
- **Refresh token:** 256-bit random value in an **httpOnly, Secure, SameSite=Strict** cookie scoped to
  `/api/v1/auth`; DB stores only its SHA-256. Rotated on every use. Re-use of an old token = theft
  signal → the whole session family is revoked. **Grace window:** a rotated token presented again
  within `GEO_REFRESH_REUSE_GRACE_SECONDS` (60 s) *while its replacement has never been used* is a
  lost response (weak mobile signal) or two tabs refreshing together, not theft: the unused
  replacement is revoked and a new token issued (audited as `auth.refresh_retry`). After the window,
  or once the replacement has been used, the reuse rule applies. Logout and password changes revoke
  the whole family, so those tokens are never retried.
- **Keep me signed in:** the field login has this option (on by default). Off: the refresh cookie has
  no `Max-Age` (gone when the browser closes) and the server ends the session after
  `GEO_SESSION_REFRESH_TTL_SECONDS` (12 h). The choice survives token rotation and password changes.
- **Every request** re-loads the user by primary key, so deactivation, role changes and password
  changes take effect immediately (not after token expiry).
- **Frontend:** one shared refresh for concurrent 401s, then each request is retried once; on refresh
  failure the session ends and cached data is cleared.

**Brute force & enumeration**
- 5 wrong passwords → account locked 15 min (row-locked counter, safe under concurrency).
- Unknown email, wrong password, inactive and locked accounts all get the **same** 401
  `invalid_credentials` and message ("Invalid email or password. After 5 failed attempts the account is
  locked for 15 minutes."), and all run an Argon2 check, so neither timing nor responses reveal which
  accounts exist or are locked. The lockout is visible in the logs (`login blocked: account locked`)
  and an admin unlocks it by resetting the password.
- nginx rate limit on `/auth/login` (10/min per IP, burst 5) applies across all API replicas.
- nginx rate limit on `/api/v1/tags/resolve` (30/min per IP, burst 10): enough for real taps, far too
  slow to scan for tokens (128-bit, so guessing is infeasible anyway).

**NFC tag tokens**
- Stored as SHA-256 only; plaintext exists once (batch response / CLI file) for writing tags.
- Never in logs or audit entries: the field app sends the token in a POST body; the gateway logs
  `/t/<token>` page loads as `/t/***`; validation errors never echo input. Tests capture all log
  output (incl. SQL parameters) and audit rows and assert the token is absent.
- `Referrer-Policy: no-referrer` keeps the tag URL out of `Referer` headers.

**Resolve outcomes** (`next_action` / `outcome`)
| Tag | SALES | ENGINEER | ADMIN / VIEWER |
|---|---|---|---|
| UNASSIGNED | `register` / `ready_to_register` | `none` / `not_registered` | `none` / `view_only` |
| ACTIVE | `none` / `already_registered` | `verify` / `ready_to_verify` | `none` / `view_only` |
| ACTIVE, console RETIRED | `none` / `asset_retired` | `none` / `asset_retired` | `none` / `view_only` |
| REVOKED | `none` / `tag_revoked` | `none` / `tag_revoked` | `none` / `tag_revoked` |

**Web hardening (gateway)**
- CSP: `default-src 'self'`, `frame-ancestors 'none'`, `object-src 'none'`, no third-party origins.
- `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`,
  `Cross-Origin-Opener-Policy: same-origin`.
- `Permissions-Policy`: camera/geolocation/NFC allowed only in the field app; all off in the admin app.
- Cookie endpoints verify the `Origin` header (CSRF defence in depth); CORS allows listed origins only.
- Post-login redirects accept same-app relative paths only (no open redirects).

**Data & infrastructure**
- Least-privilege DB roles: `geo_owner` (DDL, migrations only) and `geo_app` (data only). Verified:
  `geo_app` cannot drop/alter tables or disable the audit trigger.
- Containers: non-root, read-only root filesystem, all Linux capabilities dropped, `no-new-privileges`.
- Startup refuses weak/default secrets, the development DB password or storage key, `*`/http CORS
  origins, http public URLs or insecure cookies in staging/production (E14-3).
- Request IDs are validated (no log injection); X-Forwarded-For trusts only the configured proxy hops.
- Search input escapes SQL `LIKE` wildcards; all queries are parameterised (SQLAlchemy).
- Passwords (ASVS 5.0): 10–128 chars, any characters (passphrases welcome), not trivially
  repetitive, not one of the common passwords (SecLists top 10,000, stored hashed in
  `core/common_passwords.sha256`), no company/product words, no email name.
- Personal data (names, mobiles) is never written to logs; client viewers never receive staff
  emails or mobiles (guard test); retention clean-up `purge-expired` (E14-6).

**Hardening (E14)** — full review in `docs/security-checklist.md` (OWASP ASVS 5.0 L1).
- Gateways (E1-14: the frontend web server and the backend's API gateway share
  `snippets/http-common.conf`, `api-proxy.conf`, `storage-proxy.conf`): web HTTP site
  (`sites/http.conf`) or TLS site (`sites-tls/`, `infra/frontend.tls.yml`:
  TLS 1.2/1.3, HSTS via `$hsts`, HTTP→HTTPS, unknown hosts refused); optional admin IP allowlist
  (`allowlist/admin.conf`, `geo $admin_ip_allowed`); rate-limited calls get a JSON 429 with
  `Retry-After`; the API's own copies of security headers are hidden so none is duplicated.
- API: `BodyLimitMiddleware` (413 `request_too_large` over `GEO_MAX_REQUEST_BYTES`, also for
  chunked bodies); guard tests: every endpoint needs sign-in except health/login/refresh/logout,
  every input string/list is bounded (`tests/test_security_guards.py`).
- Sign-in from the apps gives up after 20 s (`LOGIN_TIMEOUT_MS`) with a clear message.
- CI `security` job: gitleaks (history) + Trivy (3 images, HIGH/CRITICAL with a fix) +
  `check-gateway.sh`, with checksum-pinned binaries (`scripts/get-security-tools.sh`).

---

## 8. Logging & observability

- **Format:** one JSON object per line on stdout (API, vision, gateway), e.g.
  ```json
  {"ts":"2026-11-05T05:46:07.466+00:00","level":"INFO","logger":"geo.auth","msg":"login succeeded",
   "request_id":"a872…","user_id":"cf5f…","role":"ADMIN"}
  ```
- **Access log:** method, path, status, `duration_ms` for every request (health checks only on failure).
- **Levels:** INFO normal flow · WARNING expected failures (4xx, locked accounts, token reuse) ·
  ERROR unexpected failures with stack trace.
- **Health:** `/healthz` (liveness), `/readyz` (DB check) for load balancers / orchestrators.
- **Never logged:** passwords, tokens, cookies, request bodies, personal data.

---

## 9. Configuration reference

### API (`GEO_` prefix)
| Variable | Default | Notes |
|---|---|---|
| `GEO_ENVIRONMENT` | `local` | `local` / `test` / `staging` / `production` (last two enforce safety checks, disable docs) |
| `GEO_LOG_LEVEL` | `INFO` | |
| `GEO_DATABASE_URL` | local dev DB | `postgresql+asyncpg://user:pass@host:5432/db` |
| `GEO_DB_POOL_SIZE` / `GEO_DB_MAX_OVERFLOW` | 10 / 10 | per process |
| `GEO_DB_STATEMENT_TIMEOUT_MS` | 10000 | kills runaway queries |
| `GEO_JWT_SECRET` | dev value | **required**, 32+ random chars in staging/production |
| `GEO_JWT_ISSUER` | `geo-tagging` | |
| `GEO_ACCESS_TOKEN_TTL_SECONDS` | 900 | |
| `GEO_REFRESH_TOKEN_TTL_SECONDS` | 2592000 (30 days) | field staff stay signed in |
| `GEO_SESSION_REFRESH_TTL_SECONDS` | 43200 (12 h) | session length when "Keep me signed in" is off |
| `GEO_REFRESH_REUSE_GRACE_SECONDS` | 60 | retry window for a rotated refresh token (0 = off, max 300) |
| `GEO_REFRESH_COOKIE_NAME` | `geo_refresh` | |
| `GEO_REFRESH_COOKIE_SECURE` | `true` | `false` only for local plain-HTTP |
| `GEO_MAX_FAILED_LOGINS` / `GEO_LOCKOUT_SECONDS` | 5 / 900 | |
| `GEO_CORS_ORIGINS` | localhost dev ports | JSON list of exact origins |
| `GEO_TRUSTED_PROXY_HOPS` | 1 | reverse proxies appending X-Forwarded-For |
| `GEO_S3_ENDPOINT_URL` | `http://127.0.0.1:8333` | S3-compatible endpoint (unset = AWS S3). Compose: `http://seaweedfs:8333` |
| `GEO_S3_BUCKET` / `GEO_S3_REGION` | `geo-images` / `us-east-1` | bucket (path-style addressing) |
| `GEO_S3_ACCESS_KEY_ID` / `GEO_S3_SECRET_ACCESS_KEY` | dev values | **required** in staging/production (secret 32+ chars) |
| `GEO_S3_SAME_ORIGIN` | `true` | return pre-signed URLs as same-origin paths proxied by the gateway (no CORS, CSP unchanged) |
| `GEO_UPLOAD_URL_TTL_SECONDS` / `GEO_DOWNLOAD_URL_TTL_SECONDS` | 300 / 300 | pre-signed URL lifetimes |
| `GEO_MAX_IMAGE_BYTES` | 8388608 (8 MB) | largest accepted photo |
| `GEO_MAX_REQUEST_BYTES` | 2097152 (2 MB) | largest JSON request body (hospital import is the biggest); larger → 413 |
| `GEO_TAG_BASE_URL` | `http://localhost:8081` | prefix of every NFC tag URL (`…/t/<token>`). **Permanent once tags are written**; must be `https://` in staging/production. Use a dedicated tag domain owned by the client (e.g. `https://tag.<client-domain>`) |
| `GEO_VISION_URL` | `http://127.0.0.1:8100` | |
| `GEO_VISION_SHARED_SECRET` | dev value | must match the vision service |
| `GEO_BOOTSTRAP_PASSWORD` | – | read by `create-admin` only |
| `GEO_DEMO_PASSWORD` | – | read by `seed-demo` only (password for all demo accounts) |
| `GEO_ADMIN_BASE_URL` | `http://localhost:8080` | admin dashboard URL used in alert email links |
| `GEO_NOTIFY_INTERVAL_SECONDS` | 15 | in-process notification sender interval; `0` = off (schedule `send-notifications` instead). The sender only starts when a channel is configured |
| `GEO_SMTP_HOST` / `GEO_SMTP_PORT` | – / 587 | SMTP server for alert emails (empty host = email off). Compose default: `mailpit` / 1025 |
| `GEO_SMTP_SECURITY` | `starttls` | `starttls`, `tls` or `none` (`none` refused in staging/production) |
| `GEO_SMTP_USERNAME` / `GEO_SMTP_PASSWORD` / `GEO_SMTP_FROM` | – / – / `Geo Tagging <alerts@localhost>` | SMTP login (optional) and sender |
| `GEO_SMS_GATEWAY_URL` / `_USERNAME` / `_PASSWORD` | – | SMS Gateway for Android send URL (empty = SMS off; `https://` required in staging/production) and Basic-auth credentials |
| `GEO_GEOCODER_URL` | `https://nominatim.openstreetmap.org` | address lookup for the hospital import (empty = off; the client may host their own Nominatim) |
| `GEO_GEOCODER_USER_AGENT` | `GeoTagging/1.0 (Translumania console registry)` | identifying app name sent to Nominatim; **production: include an operator contact email** (Nominatim usage policy) |

### Vision (`GEO_VISION_` prefix)
`GEO_VISION_ENVIRONMENT`, `GEO_VISION_LOG_LEVEL`, `GEO_VISION_SHARED_SECRET` (32+ chars in
staging/production), `GEO_VISION_MAX_IMAGE_BYTES` (default 8 MB), `GEO_VISION_OCR_THREADS` (2),
`GEO_VISION_OCR_CONCURRENCY` (2), `GEO_VISION_WARMUP` (true).

### Docker stack (`infra/.env`)
`POSTGRES_PASSWORD`, `GEO_OWNER_PASSWORD`, `GEO_APP_PASSWORD`, `GEO_JWT_SECRET`,
`GEO_VISION_SHARED_SECRET`, `GEO_CORS_ORIGINS`, `GEO_REFRESH_COOKIE_SECURE`, `GEO_TAG_BASE_URL`,
optional `EXTRA_CA_FILE`.

### Frontend
`VITE_API_BASE_URL` (optional; defaults to the page's own origin, which is the normal setup behind the
gateway). `GEO_API_PROXY` (dev server only; where Vite proxies `/api`, default `http://127.0.0.1:8000`),
useful when port 8000 is taken, e.g. `GEO_API_PROXY=http://127.0.0.1:8010 pnpm --filter @geo/field-web dev`.

---

## 10. Commands

### First-time setup
```bash
corepack enable pnpm                 # once per machine; add --install-directory ~/.local/bin if /usr/local/bin isn't writable
make install                         # uv sync (api, vision) + pnpm install
cp infra/.env.example infra/.env     # fill in secrets: openssl rand -base64 48
pnpm exec playwright install chromium   # browser used by `make e2e`
```

Local PostgreSQL (role and both databases, once):
```bash
psql -d postgres -c "CREATE ROLE geo LOGIN PASSWORD 'geo_dev_password'" \
  -c "CREATE DATABASE geo OWNER geo" -c "CREATE DATABASE geo_test OWNER geo"
make migrate
```

### Run everything in Docker
```bash
make up                              # build + start: admin http://localhost:8080, field http://localhost:8081
make logs                            # follow all logs
make down                            # stop
docker compose -f infra/backend.compose.yml --env-file infra/.env ps
```

### Create the first admin
```bash
# Docker stack
docker compose -f infra/backend.compose.yml --env-file infra/.env run --rm -T \
  -e GEO_BOOTSTRAP_PASSWORD='<strong password>' api \
  python -m app.cli create-admin --email you@example.com --name "Your Name"

# Local dev (prompts for the password)
make admin EMAIL=you@example.com NAME="Your Name"
```

### Demo data (local / staging only)
```bash
make seed-demo                                  # prompts for the demo password
GEO_DEMO_PASSWORD='<password>' make seed-demo   # non-interactive
# Docker stack:
docker compose -f infra/backend.compose.yml --env-file infra/.env run --rm -T \
  -e GEO_DEMO_PASSWORD='<password>' api python -m app.cli seed-demo --email-domain example.com
```
Creates 5 demo hospitals (real cities, fictitious names) and one account per field/viewer role:
`demo.sales1`, `demo.sales2`, `demo.engineer1`, `demo.engineer2`, `demo.viewer` at the email domain.
Idempotent (re-running skips what exists), audited, and refused when `GEO_ENVIRONMENT=production`.
Tags, assets and visits are added to the seed as those features land.

### Object storage (images)
```bash
make storage-up      # local SeaweedFS (S3 API on 127.0.0.1:8333) + create the bucket; needed by make test
make storage-down    # stop it (data kept in the geo-s3-dev-data Docker volume)
cd services/api && uv run python -m app.cli init-storage   # create the bucket on any S3 endpoint
```
**How uploads work:** the phone asks the API for an upload slot → the API checks type and size,
picks the object key and returns a pre-signed PUT URL (signing `Content-Type` and `Content-Length`)
plus a signed ticket → the phone PUTs the photo **directly to storage** through the gateway path
`/geo-images/…` (same origin; image bytes never pass through the API) → the phone presents the ticket
to finish the upload (E6-2). Nothing in the bucket is readable without a signed URL; signatures never
appear in logs (access log uses the path only; the storage location's error log is critical-only).
In production with cloud storage, point `GEO_S3_ENDPOINT_URL` at it and change the gateway's
`proxy_pass` (and `Host`) in `infra/nginx/snippets/storage-proxy.conf` to the provider's endpoint.

### NFC tags (CLI)
```bash
cd services/api && uv run python -m app.cli create-tags --count 10 --out ~/tags-batch-1.csv
```
Creates UNASSIGNED tags and writes `code,url` to a **new** file (never overwrites; owner-only
permissions). That file is the only copy of the tag URLs: keep it private and delete it once the
tags are written. Outside production the command prints a TEST TAGS warning: label those tags TEST
and never install them. The admin dashboard's "Create tags" does the same (task E4-5).

**Tag token rules:** 128-bit random token, only its SHA-256 is stored; tokens and tag URLs never
appear in logs, audit entries, error messages or request paths (resolution uses a POST body). Tests
assert this, including SQL statement logs.

### Map tiles (E13)
```bash
make tools                                   # pmtiles CLI v1.31.2 into tools/ (SHA-256 checked, git-ignored)
make tiles                                   # Maharashtra, zoom 0-14 → infra/tiles/basemap.pmtiles (~285 MB)
TILES_AREA=india TILES_MAXZOOM=15 make tiles # production: all India (~5.3 GB; zoom 14 ≈ 2.5 GB)
TILES_BUILD=20261108 make tiles              # a specific Protomaps daily build (default: newest)
```
Map data: OpenStreetMap (ODbL), packaged daily by Protomaps (build.protomaps.com). The file is
served by the gateway (`/tiles/`) and, in dev, by a Vite plugin on the admin dev server. Rebuild it
when you want fresher map data (e.g. quarterly).

### Help screenshots and PDF guides (E12-17)
```bash
make local-up        # photo storage (and run the vision service on :8100)
make guides          # clean demo data → apps/*/public/help/*.jpg + docs/guides/*.pdf
```
Re-run after changing a screen or a guide's text (`pages/help/guides.ts` in each app).

### Security (E14)
```bash
make security-scan     # gitleaks (secrets) + Trivy (images; build them first with make up)
make check-gateway     # nginx -t for the HTTP and TLS gateway configs
uv run python -m app.cli purge-expired   # retention clean-up (daily in production)
```

### Alerts and notifications (CLI)
```bash
cd services/api
uv run python -m app.cli flag-overdue          # daily: OVERDUE_VISIT alerts (no visit in 60 days)
uv run python -m app.cli send-notifications    # send due alert emails/SMS now (if the in-process sender is off)
uv run python -m app.cli test-notification --email you@example.com --phone +919800000000
```
Local email inbox (Mailpit, started by `make up`): http://localhost:8025. Dev API outside Docker:
add `GEO_SMTP_HOST=127.0.0.1 GEO_SMTP_PORT=1025 GEO_SMTP_SECURITY=none` to send to it. Production
setup (SMTP relay, SMS gateway), message rules and troubleshooting: `docs/notifications.md`.

### Pre-commit hooks
```bash
uvx pre-commit install           # once per clone
uvx pre-commit run --all-files   # check everything (~30 s)
```
Runs ruff format/check and mypy (API, vision), prettier, eslint and tsc on staged changes, plus checks
for large files, private keys and merge markers. Formatters fix files in place; re-stage and commit
again. CI still runs the full suite.

### Local development without Docker
```bash
make migrate                                         # alembic upgrade head (databases from First-time setup)
cd services/api && GEO_REFRESH_COOKIE_SECURE=false uv run uvicorn app.main:create_app --factory --reload --port 8000
cd services/vision && uv run uvicorn app.main:create_app --factory --reload --port 8100
pnpm --filter @geo/admin-web dev                     # http://localhost:5173 (proxies /api → :8000)
pnpm --filter @geo/field-web dev                     # http://localhost:5174
```
If ports 8000/5173 are taken, use other ports, point the dev servers at the API with `GEO_API_PROXY`
and add the new web origin to `GEO_CORS_ORIGINS` (full example in the README, "Local development").

### Database migrations
```bash
cd services/api
uv run alembic revision --autogenerate -m "describe change"   # review the generated file!
uv run alembic upgrade head
uv run alembic downgrade -1
uv run alembic check                                          # fails if models and migrations differ
```

### Tests & quality
```bash
make test            # everything below
make api-test        # ruff format --check, ruff check, mypy --strict, pytest --cov (≥ 90%)
make vision-test
make web-test        # prettier --check, eslint, tsc, vitest
make build           # production bundles
make lint            # ruff check + eslint only
pnpm format          # auto-fix formatting (prettier); Python: uv run ruff format .
E2E_ADMIN_PASSWORD='<admin password>' make e2e    # Playwright against `make up`
cd services/api && uv run pip-audit               # Python dependency vulnerabilities
pnpm audit --prod                                 # JS dependency vulnerabilities
cd services/api && uv run alembic check           # model/migration drift (also in CI)
```
API tests need a PostgreSQL test database; configure with `GEO_TEST_DATABASE_URL` (app role, default
`geo:geo_dev_password@127.0.0.1:5432/geo_test`) and `GEO_TEST_ADMIN_DSN` (superuser, used only to clean
tables between tests; default role `postgres`). With Homebrew PostgreSQL the superuser is your macOS
user: `GEO_TEST_ADMIN_DSN="postgresql://$USER@127.0.0.1:5432/geo_test" make test`.

**e2e without Docker.** Playwright reads `E2E_ADMIN_URL`, `E2E_FIELD_URL`, `E2E_ADMIN_EMAIL`,
`E2E_ADMIN_PASSWORD` (and optional `PW_CHROMIUM_PATH`). Against the Vite dev servers, skip the two tests
that check gateway (nginx) headers:
```bash
E2E_ADMIN_URL=http://localhost:5173 E2E_FIELD_URL=http://localhost:5174 \
E2E_ADMIN_EMAIL=you@example.com E2E_ADMIN_PASSWORD='<password>' \
  pnpm exec playwright test --grep-invert "headers|grants camera"
```

### Production-like check without building images
Runs the real gateway config and least-privilege database roles locally, so headers, log masking,
rate limits and `geo_app` permissions are exercised exactly as in the compose stack (only the API runs
on the host instead of in a container):
```bash
# 1. Roles + database exactly as infra/postgres/init/01-roles.sh (copy with the DB renamed to geo_stack)
sed -e 's/CREATE DATABASE geo OWNER/CREATE DATABASE geo_stack OWNER/' -e 's/^\\connect geo$/\\connect geo_stack/' \
  infra/postgres/init/01-roles.sh > /tmp/roles.sh
GEO_OWNER_PASSWORD=<owner pw> GEO_APP_PASSWORD=<app pw> POSTGRES_USER=$USER POSTGRES_DB=postgres bash /tmp/roles.sh
# 2. Migrate as geo_owner; run the API as geo_app
cd services/api
GEO_DATABASE_URL=postgresql+asyncpg://geo_owner:<owner pw>@127.0.0.1:5432/geo_stack uv run alembic upgrade head
GEO_DATABASE_URL=postgresql+asyncpg://geo_app:<app pw>@127.0.0.1:5432/geo_stack GEO_REFRESH_COOKIE_SECURE=false \
  GEO_TAG_BASE_URL=http://localhost:18081 GEO_CORS_ORIGINS='["http://localhost:18080","http://localhost:18081"]' \
  uv run uvicorn app.main:create_app --factory --port 8011 --no-access-log
# 3. Gateway: stock nginx image + real config (upstream port changed) + built SPAs (pnpm build)
sed 's/server api:8000;/server api:8011;/' infra/nginx/nginx.conf > /tmp/nginx.conf
docker run -d --name geo-gateway-test --add-host api:192.168.5.2 -p 18080:8080 -p 18081:8081 \
  --read-only --tmpfs /tmp --cap-drop ALL \
  -v /tmp/nginx.conf:/etc/nginx/nginx.conf:ro -v $PWD/infra/nginx/snippets:/etc/nginx/snippets:ro \
  -v $PWD/apps/admin-web/dist:/usr/share/nginx/html/admin:ro -v $PWD/apps/field-web/dist:/usr/share/nginx/html/field:ro \
  nginxinc/nginx-unprivileged:1.27-alpine
# 4. Full e2e (all tests, incl. gateway headers)
E2E_ADMIN_URL=http://localhost:18080 E2E_FIELD_URL=http://localhost:18081 \
  E2E_ADMIN_EMAIL=<admin> E2E_ADMIN_PASSWORD=<pw> pnpm exec playwright test
```
`192.168.5.2` is how Rancher Desktop (Lima) containers reach the Mac's localhost; with Docker Desktop
use `host.docker.internal`. The e2e sign-in helper (`e2e/helpers.ts`) waits and retries when the
gateway's login rate limit (10/min per IP) answers 429, because the whole suite runs from one IP.

### After changing the API
```bash
make openapi         # regenerates packages/api-client/openapi.json and src/schema.d.ts
```

### Building behind a corporate TLS-inspecting proxy
```bash
cp /path/to/corporate-ca.pem infra/certs/proxy-ca.pem
EXTRA_CA_FILE=./certs/proxy-ca.pem make up        # CA used only during image builds
```

---

## 11. Testing strategy

| Layer | Tool | What it covers |
|---|---|---|
| API | pytest + httpx (ASGI) on **real PostgreSQL** (no mocks) | Auth flows, lockout under concurrency, token rotation/reuse, forged tokens, RBAC per role, validation, audit entries, DB constraints & audit immutability, config safety, CLI |
| Vision | pytest | Internal auth, request IDs, secret enforcement |
| Web packages | Vitest | Token refresh single-flight, retries with body replay, error mapping, formatters |
| Web apps | Vitest + Testing Library (real API client, fake network) | Login, redirects (incl. open-redirect guard), role routing, users list/filter/debounced search/create/deactivate, server error mapping |
| End to end | Playwright vs full Docker stack | Admin sign-in → create user → reload keeps session → sign-out; NFC-tap resume on mobile; no tokens in browser storage; security headers; 48 px touch targets |

Current numbers: API 195 tests (98% coverage), vision 58 (98%), web 104, e2e 14 (field tests run Chromium's fake camera fed with a real label photo, `e2e/fixtures/label-53941.y4m`).

---

## 12. Performance

- Async I/O end to end (uvicorn + asyncpg); bounded connection pool with pre-ping and statement timeout.
- Password hashing runs in a worker thread so it never blocks other requests.
- Pure-ASGI middleware (no BaseHTTPMiddleware overhead); GZip for responses ≥ 1 KB.
- Indexes for every list/filter query; pagination capped at 100.
- Frontend: route-level code splitting; React in a long-cached chunk; Ant Design split per page
  (admin first load ~255 KB gzip; field app ~105 KB gzip); content-hashed assets cached for a year,
  `index.html` revalidated on every load.
- Debounced search (300 ms) and cached queries (30 s) avoid unnecessary requests.
- Measured locally: `/auth/me` ≈ 4 ms, users list ≈ 6 ms, login ≈ 90 ms (Argon2, intentional).

---

## 13. Decisions log

| Decision | Reason |
|---|---|
| Monorepo, 5 deployable units (not finer microservices) | 350 assets don't justify network hops and distributed transactions; modules can be extracted later |
| Separate vision service | Heavy ML dependencies and CPU load isolated from the API |
| Two web apps (admin, field) | Field app stays tiny and fast on phones; admin gets a full UI kit |
| Serial from DataMatrix barcode, OCR only for REF/date | Barcode is exact; OCR verified 4/4 on real labels for the remaining fields |
| Self-hosted OCR and map tiles | No per-call costs, no third-party data sharing, works on the client's private network |
| Enums as VARCHAR + CHECK | Adding values doesn't need Postgres enum migrations |
| Refresh token in httpOnly cookie, access token in memory | XSS can't steal a persistent credential |
| Audit log enforced by DB trigger + separate app role | Even an application bug or leaked app credential cannot rewrite history |
| Proven framework majors (Vite 7, TS 5.9, React Router 7, ESLint 9) | Newer majors (Vite 8, TS 7, Router 8) were too recent for a production baseline |
| MinIO removed from the sprint-1 stack | MinIO stopped publishing free images; S3-compatible storage is chosen in E6 |
| uv installed from PyPI in Dockerfiles; optional build-time CA secret | Works behind registry-blocking or TLS-inspecting corporate proxies |

---

## 14. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| API exits at startup with "must be a random value of at least 32 characters" | Weak/default secret in staging/production; set real `GEO_JWT_SECRET` / `GEO_VISION_SHARED_SECRET` |
| Login works but session is lost on reload | Refresh cookie not stored: over plain HTTP set `GEO_REFRESH_COOKIE_SECURE=false` (local only); check `GEO_CORS_ORIGINS` contains the exact origin |
| 403 `bad_origin` on login/refresh | The page's origin isn't in `GEO_CORS_ORIGINS` |
| 429 on login | Gateway rate limit (10/min/IP); wait a minute |
| 429 when opening tags | Gateway limit on tag resolution (30/min/IP); several phones behind one hospital NAT can share it. Raise `rate=` in the `tag_resolve` zone if this happens in practice |
| Correct password but "Invalid email or password" | Account locked after 5 failures (log line `login blocked: account locked`) or deactivated; an admin resets the password to unlock |
| Field app shows "No connection" | The API was unreachable when the app opened; it retries when the phone is back online (or tap Try again). The session is kept |
| "Update available" / "Something went wrong" page | A page file failed to load (new release or offline) or a screen crashed; Reload. Persistent crashes: check the browser console and API logs by request ID |
| Tests fail with "Object storage not reachable" | Start it: `make storage-up` (Docker/Rancher must be running) |
| Upload PUT returns 403 `SignatureDoesNotMatch` | The file's size or type differs from what was declared, the URL expired (5 min), or a proxy changed the `Host` header (must equal the storage endpoint's host) |
| `create-admin` says invalid email for `@something.local` | Reserved domains are rejected by the email validator; use a real domain |
| `/readyz` returns 503 | Database unreachable or credentials wrong |
| Docker build: certificate verify failed | TLS-inspecting proxy; use `EXTRA_CA_FILE` (section 10) |
| CI fails "API client is up to date" | Run `make openapi` and include the regenerated files |
| Vision container killed (exit 137 / OOMKilled) or OCR very slow in Docker | OCR needs ~600 MB per process: give the container ≥ 1.5 GB and the Docker VM ≥ 4 GB; on Rancher Desktop turn off Kubernetes if unused (it can take most of a 2 GB VM) |
| `make up` stalls on the gateway build, or "failed to receive status … EOF" | Docker VM out of memory (the gateway image builds both SPAs). Give Docker Desktop / Rancher Desktop ≥ 4 GB, stop unused containers/Kubernetes, or run without Docker (section 10) |
| `docker` says "Cannot connect to the Docker daemon" while Rancher Desktop is running | Stale host socket after a VM crash: quit and reopen Rancher Desktop (`rdctl shutdown`, then open it) |
| API tests fail connecting as `postgres` | Homebrew PostgreSQL has no `postgres` role; set `GEO_TEST_ADMIN_DSN` (section 10, Tests) |
| Playwright: "Executable doesn't exist … Please run playwright install" | `pnpm exec playwright install chromium` (needed after Playwright upgrades) |
| `Port 5173 is already in use` / API port taken | Use other ports with `GEO_API_PROXY` + `GEO_CORS_ORIGINS` (README, "Local development") |

---

## 15. Development workflow: Claude Code in VS Code and the progress board

**Tooling.** The project is developed with **Claude Code in VS Code** (the Claude Code extension),
opened at the repository root. Claude Code reads `CLAUDE.md` automatically at the start of every
session; that file holds the rules below so they are followed every time. Run all commands from the
repository root in VS Code's integrated terminal.

**Local prerequisites (macOS):** Python 3.12+, uv, Node 22, pnpm 10, PostgreSQL 16 and Docker Desktop.
Then `make install`, and create the dev/test databases as described in section 10 and the README.

**Working rules (summary of `CLAUDE.md`).**
- Never run `git commit` / `git push`; the owner commits.
- Follow `docs/TASKS.md` in order; finish each task fully (code, tests, docs, board) before the next.
- Keep `make test` green; run e2e for user-facing flows; `make openapi` after API changes.

**Progress board.**
- Live board: https://claude.ai/artifact/3qhj2GC4yuJ9jQKZNXR48D (private to the owner; share it from
  the page's Share menu, and give edit access to anyone who should change statuses).
- Source of truth: `docs/progress-board.json` (all 108 tasks: id, epic, title, owner, estimate,
  dependencies, `status`, `note`; plus `current_sprint`, `updated_at`, `updated_by`).
- Statuses: `todo`, `in_progress`, `done`, `blocked`. Overall progress is weighted by estimated
  effort (dev-days), so a 2-day task counts more than a half-day one.

Every time a task starts, finishes or gets blocked:
1. Update the task in `docs/progress-board.json` (status, one-line note, `updated_at`, `updated_by`).
2. Update `docs/progress.md`.
3. Update the live board: Claude writes it directly with the `ArtifactData` tool when that tool is
   available in the session; otherwise open the board, select **Sync from repo file**, choose
   `docs/progress-board.json` and select **Apply to board**. The sync makes the board match the file
   exactly (changed tasks are rewritten, tasks removed from the file are removed from the board).

Editors can also change a status directly on the board. Those changes are not written back to the
repository automatically: use **Copy board as JSON** on the board and paste it into
`docs/progress-board.json` so the file stays the source of truth.

## Backend and frontend services (E1-14)

One repository, two separately built and deployed services:

| Service | Compose file | Images | Entry point |
|---|---|---|---|
| Backend | `infra/backend.compose.yml` (project `geo-backend`) | `geo-tagging-api` (API + migrate), `geo-tagging-vision`, `geo-tagging-api-gateway` (`infra/nginx/Dockerfile.api`) | API gateway: `127.0.0.1:8090` on the server; HTTPS on `api.<domain>` with `infra/backend.tls.yml` when the backend has its own server |
| Frontend | `infra/frontend.compose.yml` (project `geo-frontend`) | `geo-tagging-web` (`infra/nginx/Dockerfile`: both apps + web server) | `:8080` dashboard, `:8081` field app (HTTPS with `infra/frontend.tls.yml`) |

- **How they connect:** the web server forwards `/api/…` and `/geo-images/…` to the API gateway,
  so browsers stay on the app's own address (cookies, CSP and tag links unchanged). Where the
  backend is comes from `BACKEND_SCHEME` / `BACKEND_HOST` / `BACKEND_PORT`, rendered at start from
  `infra/nginx/templates/backend.conf.template`. Same server: the shared Docker network `geo-edge`
  (`api-gateway:8090`). Separate servers: `https://api.<domain>` (certificate verified).
- **Protections at both gateways:** rate limits (sign-in, tag taps, typed codes, console lookups,
  API), body limits, JSON 429 with `Retry-After`, security headers. The API gateway learns the
  visitor's IP from the web server's `X-Forwarded-For`, trusted only from
  `infra/nginx/trusted-proxies/` addresses (default: private networks). The dashboard IP allowlist
  stays on the web server.
- **Commands:** `make up` (backend, waits until healthy, then frontend), `make backend-up`,
  `make frontend-up`, `make down`, `make check-gateway` (both gateways, HTTP + TLS, plus the
  HTTPS-backend mode), `make security-scan` (four images).
- **Deploys:** `.github/workflows/deploy-staging.yml` has a backend job and a frontend job; each runs
  only when its files changed since the last successful deploy (or chosen by hand), backend first
  when both changed. See `docs/staging.md`.
- Local Docker data volumes keep their old names (`geo-tagging_pgdata`, `geo-tagging_s3data`).
