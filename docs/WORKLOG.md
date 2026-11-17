# Work log: Geo Tagging (living context document)

> **After a compaction or in a new session, read in this order:** §1 Current state → §2 Feature map
> → §3 Fixed decisions → §4 Open questions → the last 3–5 entries of §8 Request log. Then
> `CLAUDE.md` rules and the board.

**Purpose.** One place that holds everything about the ongoing work: the current state, decisions,
open questions, and a running log of every request and every change. Claude reads this first at the
start of a session and after its memory is compacted, and **appends to it on every message**.

**Rules for maintaining this file**
1. On every user message: add a new entry at the end of *Request log* (request → what was done →
   files changed → results → open items). Keep entries factual and short; link to docs instead of
   repeating them.
2. Keep *Current state* (section 1) true at all times: rewrite it, don't append to it.
3. Never put secrets here (passwords, tokens, tag URLs). Say where they live instead.
4. Task statuses live in `docs/progress-board.json` (source of truth) and `docs/progress.md`; this
   file explains the *why* and the history.

---

## 1. Current state (rewrite on every update)

_Last updated: 2026-11-17, request R74 (done)._

- **Where we are:** all buildable work before E15 is done, now including **tag-less fallbacks**
  (R67: E10-5 type the tag code, E10-6 register without a tag + fit a tag later; migration head
  0009), **separate backend and frontend services** (R74, E1-14: `infra/backend.compose.yml` +
  `infra/frontend.compose.yml`, `make up` starts both; verified on Docker, Rancher quit again).
  Code is on GitHub (private repo harshitsaxena-coder/translumania-geo-tagging, first push R73) and user guidance (R57: tours, tips, Help pages,
  PDFs via `make guides`). Pre-E15 items left are
  blocked on the client / physical items (`docs/client/`). **Next:** owner sends `docs/client/` to
  Translumania; then staging, real-tag test, hospital import; then E15 QA and E16 go-live.
- **Blocked (owner chose to leave until the end):** E4-6 real NFC tags on Android + iPhone (needs the
  tag domain), E1-13 staging server.
- **Board:** https://claude.ai/artifact/3qhj2GC4yuJ9jQKZNXR48D, **synced with
  `docs/progress-board.json` again (R40)**: **93 done, 9 blocked (client/host/tags), 14 to do (E15–E16)** (after R57).
- **Last full gates (R57, 2026-11-09):** `make test` green (API 377 tests 98%, vision 58,
  field-web 72, admin-web 62, api-client 25, ui 12); native e2e 23 passed + 3 gateway-only skipped; `make build`, `make security-scan`, `make
  check-gateway` OK; migrations up to **0008**; e2e native **21 passed + 3 gateway-only skipped**
  (incl. extra questions); Docker e2e 24/24 ×3 (R54); logs clean (no tokens, tag URLs, signatures,
  recipients, 5xx).
- **Open item (for E14 hardening):** in automated runs, a sign-in retried right after a gateway 429
  (10 sign-ins/min) intermittently didn't go through (button stayed "loading" once; usually works; a
  person sees an enabled button). Not reliably reproduced. e2e now signs in once per admin file.
- **Known gaps:** 2 remote pre-commit hooks not run (permission policy); real phones/tags untested
  (E4-6); `docs/PRODUCTION_PLAN.md` and `docs/TASKS.md` missing from the repo (owner to add); local map
  file covers Maharashtra only (production builds all India with `make tiles`); email/SMS off in production until the client picks an SMTP relay /
  SMS route.
- **Waiting on the owner:** (1) tag domain; (2) real test-tag run (E4-6
  checklist); (3) the two missing plan docs; (4) E0-7 label photo set (30–50) for OCR accuracy;
  (5) OK to keep client label photos in git as fixtures?; (6) client: SMTP relay + sender domain,
  SMS route (DLT); (7) whether to stop Claude's local servers / the Docker stack / the `geo_stack`
  test DB.

## 2. Feature map (what exists today, and where)

| Area | What the user sees / can do | Main code | Epic |
|---|---|---|---|
| Sign-in & sessions | Admin + field sign-in (split layout), JWT + rotating refresh cookie (60 s grace), lockout without account enumeration, "keep me signed in" (field), offline screen keeps the session | `services/api/app/modules/auth`, `packages/react-session` | E3 |
| Users | Admin: create/edit/deactivate users, reset password; roles ADMIN / VIEWER / SALES / ENGINEER | `modules/users`, `apps/admin-web/src/pages/users` | E3 |
| NFC tags | Admin: create test tags (CSV shown once, "I have saved the file", TG-code label sheet), revoke, replace, search; tag tap → `/t/:token` decides register / verify by role | `modules/tags`, `pages/tags`, field `TagPage` | E4 |
| Photos & storage | Upload with progress/retry through same-origin pre-signed URLs (SeaweedFS locally); quality checks (blur, brightness, duplicates); cleanup of unattached photos (hourly CLI) | `modules/uploads`, `packages/api-client/src/upload.ts`, `core/storage.py` | E6 |
| Vision | Barcode (zxing-cpp) + RapidOCR label reading (serial, REF, mfg date), image quality; internal service | `services/vision` | E5 |
| Field capture | Live camera only, live barcode scan (zxing-wasm), GPS with accuracy, drafts in IndexedDB, "Check camera & GPS" | `apps/field-web/src/capture`, `pages/DeviceCheckPage` | E7 |
| Registration (sales) | 6 steps: label photo → details read from the label → hospital (nearest; add missing) → location → console photo → review (GPS) → registered; flags become alerts | `modules/registrations`, `modules/hospitals`, `pages/register` | E8 |
| Verification (engineer) | 3 steps: photo → details pre-filled ("was:" markers) → review (GPS) → result Verified / Needs review / Exception with reasons and checks passed | `modules/visits`, `modules/validation/rules.py`, `pages/verify/VerifyFlow.tsx` | E9, E11 |
| "Tag not working?" | `/scan` (engineers): tips → scan label (server reads it) → confirm → verification; last resort nearby list (2 km) with a reason | `modules/consoles`, `pages/scan` | E10 |
| Validation rules | geo-fence (accuracy-aware), GPS accuracy, photo reused/quality/freshness, floor/room change, condition, entry method, repeated manual picks | `modules/validation/rules.py` | E11 |
| Alerts | Raised automatically (grouped per console+type, escalation, rollups, overdue); admin inbox `/alerts` with evidence and actions (accept change, approve relocation, resolve, dismiss, acknowledge, assign); console → Verified when last alert closes | `modules/alerts`, `apps/admin-web/src/pages/alerts` | E11, E12-9 |
| Notifications | Alert email (SMTP; Mailpit locally at http://localhost:8025) and SMS (SMS Gateway for Android) via outbox + retries | `modules/notifications`, `docs/notifications.md` | E11-11 |
| Admin overview | KPIs (open alerts, consoles, verified recently %, overdue, visits 30 d + without-tag share), status bar, needs attention, recent visits, tags & staff | `pages/OverviewPage.tsx`, `modules/stats` | E12-1, E12-5 |
| Consoles (admin) | `/consoles` list (search, filters, sort; state in URL), `/consoles/:id` detail: cards, History (visits + photos), Audit trail; admin Edit details + Retire | `modules/assets`, `core/sorting.py`, `pages/consoles` | E12-2, E12-7, E12-8 |
| Visits (admin) | `/visits`: all visits with filters; Engineers tab (activity 7/30/90 d) | `modules/visits/queries.py`, `modules/stats`, `pages/visits` | E12-3, E12-10 |
| Visual design | Approved canvas https://claude.ai/artifact/GPNLFZCCTf2Gq264kZzUvs; navy + teal, Plus Jakarta Sans + Inter (self-hosted) | `apps/field-web/src/styles.css`, `apps/admin-web/src/theme.ts` | E7-5, E12-14 |
| Maps (admin) | Overview console map (clustered), Consoles List/Map switch, Console detail map (recorded position, allowed-distance circle, visits), Alert panel map; own OSM tiles from `/tiles/basemap.pmtiles` (`make tools`, `make tiles`); address lookup `POST /hospitals/geocode` | `components/map`, `infra/nginx/snippets/tiles.conf`, `scripts/build-tiles.sh`, `core/geocode.py` | E13, E12-6 |
| Exports, settings, hospitals (admin) | Download CSV on Consoles / Visits / Alerts; `/settings` (rules in force, validated, audited); `/hospitals` list/map/approve/edit + `/hospitals/import` (check → find positions → review on map → import); loading/empty/error states everywhere | `modules/exports`, `modules/settings`, `modules/hospitals/importer.py`, `components/ExportButton.tsx`, `components/states.tsx`, `pages/settings`, `pages/hospitals` | E12-4, E12-11, E12-12, E12-13 |
| Not built yet | Extra fields on field forms (E12-15, ask client), hardening (E14), QA (E15), deployment (E16) | — | E12–E16 |

Database migrations: 0001 schema · 0002 refresh rotation · 0003 tag lifecycle · 0004 pending
images · 0005 registration · 0006 `visits.serial_match` · 0007 alert type CONDITION_REPORTED +
`notifications`.

## 3. Fixed decisions (don't revisit)

**From the brief (R1):**
- Label reading: serial from the label's DataMatrix (zxing-cpp server, zxing-wasm browser); REF and
  mfg date via self-hosted RapidOCR; full date YYYY-MM-DD. 4/4 real labels, 12/12 fields correct.
- Maps: open source only: Leaflet + self-hosted Protomaps PMTiles + Nominatim.
- Dashboard design: first prototype (sidebar, overview, asset detail, alerts inbox); restyled in
  R27 (navy sidebar) on owner's request.
- MinIO removed. **Storage (R17):** S3 API + pre-signed URLs proxied same-origin; SeaweedFS
  locally/on-prem; managed object storage in production.

**E4 NFC tags (R12):** 128-bit tokens, SHA-256 only, shown once (CSV); resolve via POST body; tokens
never in logs (nginx `/t/***`, 30/min/IP); "I have saved the file" + leave warnings; **no QR
stickers** (TG-code sheets only); NTAG213; **locking mandatory**; `GEO_TAG_BASE_URL` configurable,
client-owned permanent tag domain recommended; no real tags until confirmed; test tags labelled TEST.

**Audit fixes (R10):** 60 s refresh grace; uniform login failures; offline session state; route
error boundaries; field "keep me signed in" (default on; off = session cookie + 12 h TTL).

**E8 registration (R20):** sales may add a missing hospital (PENDING_REVIEW, admin approves);
REF "Other" allowed and flagged; GPS fix required, accuracy > 50 m flagged; submission ID makes
registration idempotent.

**E9 verification (R22):** E11-1/3/5/6 pulled forward; reused photo → EXCEPTION; floor/room change
→ NEEDS_REVIEW and the record changes only when an admin accepts; accuracy-aware geo-fence
(definitely outside → EXCEPTION, uncertain → NEEDS_REVIEW); accuracy > 50 m → NEEDS_REVIEW;
condition chosen fresh every visit.

**Visual design (R26–R27):** field app restyled to the approved canvas; admin restyled to match
(split sign-in, navy sidebar, honest Overview); fonts self-hosted; ≥ 48 px targets; status = icon +
word + colour; sign out lives in the field account menu.

**E10 "Tag not working?" (R29):** engineers only; server proves the label serial
(`/consoles/identify`); label scan confirmed → NEEDS_REVIEW (tag needs replacing); another
console's label → EXCEPTION; nearby list ≤ 20 within 2 km, region-scoped, reason required →
NEEDS_REVIEW; ≥ 2 nearby picks in 7 days per engineer or console → EXCEPTION; console lookups
rate-limited 30/min.

**E11 alerts (R31):** E12-9 inbox pulled in; one open alert per console per type (repeats grouped,
severity escalates); console → VERIFIED when its last open alert is resolved/dismissed; overdue
check daily at 60 days, closed by the next visit; registration flags → alerts; note required to
close; MULTIPLE_ANOMALIES at 3 exceptions in 7 days per console/engineer.

**E12 Pass A (R34, owner "let's continue further" after the R33 proposal → taken as go with all 4
recommendations):** Pass A now (consoles list, console detail + history/audit, visits page +
engineer activity, real Overview), Pass B later (CSV exports, settings UI, hospitals import,
polish); viewers see all consoles read-only; admins can edit a console (hospital, floor, room, exact
location, geo-fence radius) and retire it with a reason (audited; its open alerts are dismissed with
the reason; its tag no longer verifies); overdue = no visit in `overdue_after_days` (60); map on the
detail page comes with E13.

**E13 maps (R42, owner "go" on 3 recommendations):** local dev/tests use a Pune/Maharashtra PMTiles
extract; production builds the all-India file with `make tiles` at deployment (not in git); the
open-source `pmtiles` CLI is downloaded into a git-ignored project `tools/` folder (not system-wide)
and the extract comes from the Protomaps public build; maps are admin-dashboard only (no field-app
maps). Leaflet + protomaps-leaflet, tiles served same-origin by the gateway; Nominatim called only
from the server (≤ 1 req/s, cached, identifying app name, configurable URL); OSM attribution on
every map.

**Notifications (R31):** email = SMTP via the standard library (any relay), Mailpit v1.32.0 locally,
TLS enforced in production; SMS = SMS Gateway for Android adapter (https in production); defaults:
email for REVIEW + EXCEPTION, SMS for EXCEPTION only (changeable in `app_settings.notifications`);
transactional outbox, retries 1m/5m/30m/2h then FAILED; no recipients in logs.

## 4. Open questions with the client (flag when relevant, don't block)

Network restriction approach · cloud provider · NFC tag type (NTAG213 chosen; on-metal variant if
the console surface is metal) · login method · exact legal spelling of the client name · **tag
domain** (blocks production tag writing) · **SMTP relay** for alert emails (M365 / Google Workspace /
SES; sender address + SPF/DKIM) · **SMS route** (phone-SIM gateway for low volume vs a
DLT-registered provider for India A2P SMS).

## 5. Owner preferences and working rules

- Read `CLAUDE.md` rules: never commit/push; keep `make test` green; `make openapi` after API schema
  changes; new Alembic revisions only; audit + structured log for every state change; `AppError`
  codes; frontend via `@geo/api-client`; no tokens in localStorage.
- Never use the name "TNSC" (project: **Geo Tagging**, client: **Translumania**). In every reply,
  state which board tasks changed and their new status. New tasks go into `docs/TASKS.md` and the
  board JSON (TASKS.md is currently missing from the repo).
- Don't install system software without asking. Ask before touching the owner's other projects'
  containers/services.
- Owner wants: baby-step explanations, honest test status, everything documented, this work log
  updated on every message, board updated on every task change.
- Owner's Mac: ports 8000 and 5173 are used by their `genai-studio-plan` project; Rancher Desktop
  (not Docker Desktop), VM raised to 6 GB / 7 CPU (R18) with idle Kubernetes; n8n and qdrant containers stopped by
  request (R5), `diaper-advisory` container/volume/network deleted by request (R5).

## 6. Environment notes (no secrets)

- Tools: Python 3.12/3.13, uv 0.10.7, Node 22.20, pnpm 10.28 (corepack shim in `~/.local/bin`),
  PostgreSQL 16 via Homebrew (`/opt/homebrew/opt/postgresql@16/bin`, not on PATH by default: owner to
  add to `~/.zshrc`; Claude's edit was blocked).
- Local DBs: `geo` (dev) and `geo_test` (tests), owner role `geo` / `geo_dev_password`. Tests need
  `GEO_TEST_ADMIN_DSN="postgresql://$USER@127.0.0.1:5432/geo_test"` (Homebrew has no `postgres` role).
- Production-like test setup (R14): DB `geo_stack` with roles `geo_owner` / `geo_app` (created by the
  real `01-roles.sh`, DB renamed); gateway container `geo-gateway-test` on ports 18080/18081. How-to:
  Technical Guide → "Production-like check without building images".
- Local servers Claude started (stop when the session ends): API 8010 (dev DB `geo`, sends alert
  email to Mailpit), API 8011 (`geo_stack`, as `geo_app`), vision 8100, Vite admin
  http://localhost:5175, Vite field http://localhost:5174 (Vite listens on `localhost`).
- Docker stack (`make up`): admin http://localhost:8080, field http://localhost:8081, Mailpit inbox
  http://localhost:8025 (SMTP 127.0.0.1:1025). Stack admin account `stack.admin@example.com`; field
  e2e accounts `e2e.sales.<run>` / `e2e.field.<run>`. Passwords: scratchpad files only, never here.
- e2e: `E2E_ADMIN_EMAIL=stack.admin@example.com E2E_ADMIN_PASSWORD=… pnpm exec playwright test`;
  projects admin-desktop, field-mobile, admin-alerts (runs after field-mobile).
- Test passwords were generated into Claude's session scratchpad (temporary, not in the repo). The
  owner should create their own accounts (`make admin`, `make seed-demo`; see MANUAL_TESTING Part 2).
- `infra/.env` has generated random secrets (git-ignored) and `GEO_TAG_BASE_URL`.

## 7. Where things are documented

`README.md` (setup, commands) · `docs/TECHNICAL_GUIDE.md` (architecture, API, security, config,
commands, testing, troubleshooting) · `docs/MANUAL_TESTING.md` (owner's step-by-step tests) ·
`docs/nfc-tag-writing.md` (tag domain, writing, locking, 10-tag checklist) ·
`docs/notifications.md` (alert email/SMS runbook) · `docs/progress.md` +
`docs/progress-board.json` (status) · `docs/deployment.md` · `CLAUDE.md` (rules).

---

## 8. Request log (append-only; newest at the bottom)

### R1 — Initial brief (2026-11-06)
- **Asked:** follow CLAUDE.md; read docs; decisions above. Step 1: add `docs/` to `.prettierignore`;
  check toolchain; `make install`, create role/DBs, `make migrate`; `make test` + `make build`
  (fix causes, not tests); start stack with real secrets, create admin, `make e2e`; report as table.
  Step 2: E4 in order E4-1→E4-6, design first and wait for go-ahead; E4-6 guide + checklist, mark
  blocked, continue.
- **Done:** `.prettierignore` += `docs/`. Toolchain check: pnpm and PostgreSQL missing; Docker =
  Rancher Desktop with dead socket. Found `docs/PRODUCTION_PLAN.md` and `docs/TASKS.md` missing.
  Asked permission to install.

### R2 — "check rancher desktop first and then if required run those commands"
- **Done:** started Rancher (docker still unreachable: stale host socket). Installed
  `postgresql@16` (brew, service started), pnpm via `corepack enable --install-directory ~/.local/bin`.
  `~/.zshrc` PATH edit blocked by permissions (owner to add). `make install`; role `geo`, DBs `geo`,
  `geo_test`; `make migrate` (0001). `make test` green with `GEO_TEST_ADMIN_DSN` (Homebrew has no
  `postgres` superuser); `make build` green. Replaced the five `change-me` secrets in `infra/.env`.

### R3 — "yes restart rancher"
- **Done:** restarted; docker reachable. `make up` crashed the daemon: VM out of memory (2 GB, k3s +
  other containers).

### R4 — "check which are actually used or idle, start only the needed one"
- **Done:** analysis: Kubernetes (k3s) idle with no user workloads; n8n, qdrant, diaper-advisory
  postgres idle. Proposed stopping them.

### R5 — "yes go ahead, also you can delete diaper completely"
- **Done:** stopped n8n + qdrant; deleted diaper-advisory container, volume and network (image kept).
  Restarted Rancher. Image builds hit Docker Hub timeouts / slow pnpm install; run interrupted by owner.

### R6 — "why is it taking so much time"
- **Done:** explained (registry timeouts, OOM thrashing, my sequential builds); offered to skip Docker.

### R7 — "audit the current implementation against the plan, test end to end"
- **Done:** code audit vs board/guide; black-box probe (12/18 passed). Findings: (1) refresh-token
  replay signs field staff out; (2) 500s lose request ID/headers; (3) PATCH null → 500; (4) email-name
  rule only on create; (5) lockout reveals accounts; (6) offline → login page; (7) no error boundary;
  board gaps E1-4, E1-7, E1-11, E2-5, E3-6; no e2e in CI; missing plan docs. Stopping k3s to free
  memory was blocked by permissions.

### R8 — "rather than building, can we run the apps locally?"
- **Done:** stopped the Docker build; ran API 8010, vision 8100, admin 5175, field 5174 natively.
  Added optional `GEO_API_PROXY` to both `vite.config.ts` (port 8000 is taken). e2e functional 3/3.

### R9 — "check every command is documented, fixes done or not; board link"
- **Done:** README/guide: role/DB creation, corepack, brew, `GEO_TEST_ADMIN_DSN`, Playwright install,
  e2e on dev servers, other ports, troubleshooting rows. Makefile: real `lint` target (was a no-op),
  `make help` shows targets with digits (e2e). Confirmed board == repo JSON. Reported fixes not done.

### R10 — "let's fix the findings first"
- **Done:** all 7 findings + board gaps E1-4 (pre-commit), E1-11 (offline/error screens), E2-5
  (`make seed-demo`), E3-6 (keep me signed in). Migration `0002` (refresh token `replaced_by_id`,
  `persistent`). Settings `GEO_SESSION_REFRESH_TTL_SECONDS`, `GEO_REFRESH_REUSE_GRACE_SECONDS`.
  API 74 tests, web 51, probe 18/18, e2e 5/5. Docs + board updated (reopened tasks → done).

### R11 — "yes start the next task now"
- **Done:** sent the E4 design (endpoints, token format/hashing, lifecycle, audit events, tests,
  open decisions); waited for go-ahead.

### R12 — E4 approved with 5 changes (POST resolve + log masking + rate limit + tests; shown-once CSV
with "I have saved the file" + leave warning; no QR, TG-code labels only; locking mandatory; client
tag domain recommendation, test tags only)
- **Done:** E4-1 batches + `create-tags` CLI, migration `0003` (code sequence, `revoke_reason`,
  `replaced_by_id`), `GEO_TAG_BASE_URL`; E4-2 resolve + nginx `/t/***` masking + `tag_resolve` limit;
  E4-3 list/detail/assign/revoke/replace; E4-4 field `/t/:token` screens; E4-5 admin NFC tags page;
  E4-6 `docs/nfc-tag-writing.md`, marked blocked. API 129 tests, web 72, e2e 9 functional.

### R13 — "have you tested all the APIs and features?"
- **Done:** honest list of tested vs untested (assign/replace live, engineer verify e2e, Docker stack,
  nginx→API proxy path, browser-only behaviours, real devices, remote pre-commit hooks).

### R14 — "can we test everything?" / "continue"
- **Done:** `geo_stack` DB with real roles script; least-privilege verified for `geo_app`. Gateway =
  real nginx config in stock image + production builds → **12/12 e2e** incl. headers, new e2e for
  browser-leave warning and print layout. Added `e2e/helpers.ts` (retries on the gateway's login
  rate limit). Live lifecycle via temporary spec (deleted): assign, 409 on second assign, engineer
  verify, sales already registered, replace in dashboard, old/new tag behaviour; DB + audit checked.
  Log hygiene: 0 unmasked tag paths, 0 tokens. Remote pre-commit hooks blocked by permissions.
  Documented the setup in the Technical Guide.

### R15 — "tell me what and how I can test, baby steps, and document them; maintain one ever-growing
context document; suggest a better way if any"
- **Done:** `docs/MANUAL_TESTING.md` (Parts 0–9: setup, start apps, accounts, admin users, NFC tags,
  field tag screens, optional active-tag/replace via SQL + API, automated checks, real phone, clean-up).
  This file (`docs/WORKLOG.md`). `CLAUDE.md` rule: read this file at session start / after compaction
  and append on every message. Saved the same rule to Claude's persistent memory. README docs list
  updated.
- **Suggested:** keep this file's *Current state* short so it's cheap to re-read; commit after each
  task so git history maps to these entries; CLAUDE.md is the reliable trigger because it is always
  loaded, even after compaction.
- **Open:** owner to run MANUAL_TESTING and report unticked steps.

### R16 — "what's next now, are we done with the 2nd task?"
- **Answered:** Step 2 (E4) is code-complete and tested (E4-1…E4-5 done); only **E4-6** remains,
  blocked on the owner (real test tags on Android + iPhone, tag domain). From Step 1, item 5 (`make up`
  + `make e2e` on the Docker stack) is still not done because the Rancher VM has 2 GB; everything it
  would check except the API/vision container images was covered by the production-like setup (R14).
- **Proposed next:** E6 (image storage) needs the storage decision: recommended coding against the S3
  API with pre-signed URLs (provider-neutral), SeaweedFS (Apache-2.0, maintained images) for local
  dev/on-prem, the chosen cloud's managed object storage in production. E7 (field capture: GPS,
  camera, barcode via zxing-wasm) and E5 (vision decode/OCR) can start without that decision.
- **Files changed:** this entry only. **Board:** no changes.

### R17 — "pick the blocked one at the end; start E6, E7, E5. OCR must be open source and good,
extraction proper. Refer to the attached real console photos (NFC placed on them)."
- **Photos (4 real labels):** REF/SN/date = 825Dx/53941/2024-08-01, 825D/47878/2023-06-02,
  825D/46893/2022-08-22, 825D/47074/2022-09-21. DataMatrix right of SN/date. The NFC sticker is a clear
  round tag on the plastic label panel over the "EC REP" box, partly overlapping the REF row → plastic
  surface (ordinary NTAG213 fine) and a placement rule: never cover REF, SN/date or the DataMatrix.
  Photos become the E5-5 fixture set (`services/vision/tests/fixtures/labels/`).
- **Decisions:** OCR stays RapidOCR (Apache-2.0, ONNX, self-hosted); barcode zxing-cpp (Apache-2.0).
  Image rows: an upload creates a *pending* `visit_images` row (visit_id NULL) that E8/E9 attach.
- **Progress:** (entries below as tasks complete)
- **E6-1 done:** `POST /api/v1/uploads` + `app/core/storage.py` (boto3; pre-signed PUT signing type and
  size; server-chosen keys; signed upload ticket in `app/core/security.py`); settings `GEO_S3_*`,
  `GEO_MAX_IMAGE_BYTES`; SeaweedFS 4.50 via `make storage-up`/`storage-down` (dev creds = API defaults,
  refused in production), compose `seaweedfs` service + migrate runs `init-storage`, CI starts SeaweedFS;
  nginx `snippets/storage-proxy.conf` (GET/PUT only, 10 MB, Host = storage host, error log crit-only so
  signatures never leak: found and fixed during the gateway test); Vite proxies `/<bucket>/`.
  Tests: 18 upload tests on real SeaweedFS; API total 147, 98%. Board: E6-1 done, E5-4 in progress.
- **E5-4 done:** vision `POST /v1/quality` (`services/vision/app/{imaging,quality}.py`; OpenCV, Pillow,
  NumPy); fixtures = the 4 real photos (`services/vision/tests/fixtures/labels/label-<SN>.jpg`; client
  photos committed as test data: owner may prefer otherwise). Findings: blur 242–296 vs 60; pHash
  between consoles ≥16 vs 6; photos have no EXIF (and app canvas captures won't) → freshness must use
  app capture time + upload time (E11).
- **E6-2/E6-3 done:** `POST /api/v1/uploads/complete` (`app/modules/uploads/service.py`), vision client
  `app/core/vision.py`, rules `app/core/rules.py` (`app_settings.image_quality` + defaults incl. new
  min/max brightness 40/235), migration `0004` (pending images: visit_id NULL, uploaded_by_id, kind,
  brightness), duplicate search in SQL. httpx is now a runtime API dependency. Live run with real
  vision + real photos OK. Totals: API 165 tests 98%, vision 26 99%, web 72. Board: E5-4, E6-2, E6-3
  done; E7-1 in progress.
- **E7-1…E7-4 done:** `apps/field-web/src/capture/` (useGeolocation, GpsStatus, CameraCapture,
  imageTools, barcode, drafts), `packages/api-client/src/upload.ts`, `/check` screen + Home link.
  Deps: zxing-wasm 3.1.6 (MIT), fake-indexeddb 6.2.6 (dev). Findings: DataMatrix = plain serial;
  label 46893 needs multi-scale (server + browser both read 3/4 in one whole-photo pass, 4/4 with
  rescaling); Chromium's fake camera needs Y4M (MJPEG file → "device not found"). e2e device check
  passes (GPS, live scan 53941, capture, upload via Vite proxy → SeaweedFS → real vision); scan also
  verified through the gateway under production CSP (no violations). Totals: API 165, vision 26,
  web 95, e2e 11 functional + 2 gateway-only. Board: E7-1…E7-4 done; E5-1 in progress.
- **Follow-up noted:** pending images never attached (e.g. device-check test uploads) need a cleanup
  job (E8: delete unattached images + objects after 24 h).
- **E5-1/2/3/5/6 done:** `services/vision/app/{barcode,label,ocr}.py` + `/v1/decode`, `/v1/ocr`,
  `/v1/label`. Deps: zxing-cpp 3.1.1, rapidocr 3.10.0 (bundled PP-OCRv6 small models), onnxruntime
  1.31.1 (telemetry disabled via API). Accuracy: 4 real labels 12/12; 16 degraded variants 48/48
  correct. Container: image builds (488 MB) with build-time warm-up; OCR verified with no network,
  read-only FS, no caps. Findings: ~600 MB peak per process → compose `mem_limit 1536m`, `cpus 2`;
  tiny images are upscaled to 736 px by the detector (warm-up uses a 736 px text canvas); the 2 GB
  Rancher VM with Kubernetes on cannot run full OCR batches (load 20, swapping): recommend turning
  Kubernetes off or 4 GB. Totals: API 165 (98%), vision 58 (98%), web 95; e2e 11 functional + 2
  gateway. Board: E5-1, E5-2, E5-3, E5-5, E5-6 done; Sprint 2 complete except E4-6.

### R18 — "I have increased the VM: memory 2 GB → 6 GB, CPUs → 7"
- **Plan:** finish the checks the small VM blocked: (1) vision container reading all 4 labels offline,
  (2) Step 1 item 5: full `make up` (all images built) + admin + `make e2e` against the real stack.
- **Done:** (1) vision container, production limits (1.5 GB, 2 CPUs), no network, read-only, no caps:
  4/4 labels fully correct, ~1 s each, warm-up 0.3 s. (2) `make up`: all images built, all services
  healthy in ~90 s (schema 0004, bucket created, vision warm-up 450 ms); admin created via
  `compose run`; `make e2e` **13/13** on the real stack (incl. header tests and the device check
  through gateway → SeaweedFS → API → vision). Stack logs: 0 unmasked tag paths, 0 signatures,
  0 tokens. **Step 1 item 5 is now complete.** Removed temporary image geo-vision:test.
- **Files changed:** docs only (progress.md, this file). **Board:** no status changes.

### R19 — "can we unblock the tasks which are blocked?"
- **Blocked:** E1-13 (staging environment: needs a target host; cloud provider is an open client
  question) and E4-6 (needs physical NTAG213 test tags + an Android phone + an iPhone; production tag
  writing also needs the confirmed tag domain).
- **Analysis:** E4-6's *test run* does not need the final domain: test tags can point at the owner's
  Mac on the LAN (192.168.29.189, Docker stack on :8081). Only *production* writing waits for the
  domain. E1-13 can be prepared fully (deploy workflow, staging compose overrides, TLS, runbook) and
  then only needs a VM + DNS name + secrets.
- **Asked the owner:** whether they have test tags + phones now, and how to proceed with staging.
- **Owner answered:** E4-6 → leave for later (blocked until real tags, picked up at the end);
  E1-13 → leave blocked; continue with E8. **Board:** no changes.

### R20 — E8 design approved ("yes I agree, go ahead")
- **Decisions:** (1) sales can add a missing hospital → `PENDING_REVIEW`, flagged for admin → new task
  **E8-5**; (2) REF not in the allowed list → allowed as "Other" (typed) and flagged; (3) registration
  requires a GPS fix of any accuracy; > 50 m allowed but flagged. Order: E8-5 → E8-2 → E8-1/E8-4 →
  cleanup command → E8-3 → e2e.
- **Noted:** E16-4 still says "print QR fallback sheet": contradicts the no-QR decision; board note added.
- **Backend done:** E8-5 (`app/modules/hospitals/`), E8-2 + E8-1 + E8-4 (`app/modules/registrations/`),
  vision client `label()`, rules `allowed_ref_numbers`, migration 0005 (hospital status/creator,
  visits.client_submission_id), CLI `cleanup-uploads`. Tests: hospitals 9, registrations 21; API total
  195, 98%. Board: E8-5, E8-2, E8-1, E8-4 done; E8-3 in progress.
- **E8-3 done:** `apps/field-web/src/pages/register/` (model.ts, steps.tsx, RegisterPage.tsx; route
  `/t/:token/register`); 9 component tests; e2e "sales registers a console" (fake camera with real label
  53941 → real OCR → edit serial to a unique E2E value → nearest hospital → photo → registered →
  engineer sees Verify console). Fixed the older e2e that expected the placeholder heading. Rebuilt the
  Docker stack (schema 0005): `make e2e` 14/14. Docs: guide (API rows, data model, registration,
  cleanup), deployment.md (hourly cleanup job, vision sizing), MANUAL_TESTING Part 6 rewritten to use
  the real registration. Totals: API 195 (98%), vision 58 (98%), web 104. Board: E8-3 done; E8 complete.

### R21 — "yes continue" (to the E9 design offer)
- **Asked:** proceed to E9 (engineer verification). Following the agreed pattern: design first, wait
  for go-ahead.

### R22 — E9 design approved ("yes")
- **Decisions:** (1) pull E11-1 (rule framework), E11-3 (location rules), E11-5 (photo rules), E11-6
  (status machine) into E9; alerts (E11-7/8) stay in E11. (2) Reused photo (exact/near duplicate) →
  EXCEPTION. (3) Floor/room changed → NEEDS_REVIEW; asset master unchanged until an admin accepts.
  (4) Geo-fence accuracy-aware: definitely outside (distance − accuracy > radius) → EXCEPTION;
  uncertain → NEEDS_REVIEW; GPS accuracy > 50 m → NEEDS_REVIEW.
- **Done (backend):** `app/core/rules.py` `VerificationRules` (radius 100 m, weak accuracy 50 m, photo
  age 30 min from app_settings); `app/modules/validation/rules.py` (7 pure rules + `outcome`);
  `app/modules/visits/{schemas,service,router}.py` → `POST /api/v1/visits` (engineer only);
  `own_pending_image` moved to `uploads/service.py`; tag resolve now returns `condition`.
- **Files:** above + `app/main.py`, `tags/schemas.py`, `registrations/service.py`,
  `tests/test_validation_rules.py` (23), `tests/test_visits.py` (16), `packages/api-client` regenerated.

### R23 — "continue" (after context compaction)
- **Did:** wrote `tests/test_visits.py`. Fixes found by it: (1) response 500 because stored rule
  records carry `details` (kept for the dashboard; the engineer response now picks rule/result/message
  only); (2) concurrent retries of one submission → 409 `image_in_use`: the duplicate check now runs
  again after the tag row lock, so retries get the first result.
- **Results:** API 234 tests pass, coverage 98%; ruff + mypy (app) clean; `make openapi` done.
- **Board (mid-request):** E9-1, E11-1, E11-3, E11-5, E11-6 → done; E9-2 → in progress.
- **Then (field app):** shared `pages/common/{photo.ts,ui.tsx}` (Shell, StepBar, ConsolePhoto,
  ConditionChoices, upload hook; registration now uses them, behaviour unchanged);
  `pages/verify/{model.ts,VerifyPage.tsx,verify.test.tsx}`: 3 steps + result screen; route
  `/t/:token/verify` → VerifyPage; `NextStepPage.tsx` deleted (placeholder no longer used);
  `styles.css` (step bar fits any count, textarea, ok/warn alerts); `app.test.tsx` updated.
- **e2e:** `e2e/field.spec.ts` new test "engineer verifies on site → Verified; from 2 km away →
  Exception". Chromium's fake camera repeats one frame and photos are checked against all earlier
  uploads, so this test alone replaces the camera with a random canvas scene per page load (upload,
  vision and rules stay real).
- **Docs:** TECHNICAL_GUIDE (POST /visits row, verification screens, validation-engine rule table),
  MANUAL_TESTING (intro updated; new Part 6b "Verify a console"), progress.md (E9 section; stale
  "Next: sprint 2" heading removed).
- **Results:** `make test` exit 0 (API 234 / 97.7%, vision 58 / 98.5%, field 56, admin 25,
  api-client 22, ui 12); `make build` exit 0; `make up` rebuilt; e2e 15/15 (run with
  `E2E_ADMIN_EMAIL=stack.admin@example.com`; password kept in the session scratchpad, never here);
  stack logs: 0 unmasked `/t/`, 0 signatures, 0 5xx.
- **Board (final):** E9-1, E9-2, E9-3, E11-1, E11-3, E11-5, E11-6 → done; sprint text updated (repo
  file + live board). Totals: 54 done, 2 blocked (E1-13, E4-6), 53 to do.
- **Open:** E11-8 (admin accepts floor/room changes) and E11-7 alerts still to do; admins can't see
  visits until E12.


### R24 — "are you making any changes to UI, what epics can I see in the UI from the frontend side?"
- **Answered (no code changes):** UI exists in two apps. Field app (`:5174` dev / `:8081` stack):
  sign-in (E3), home + "Check camera & GPS" (E7), tag landing (E4), registration (E8), verification +
  result (E9). Admin dashboard (`:5175` / `:8080`): sign-in (E3), Users (E3), NFC tags (E4), and an
  Overview placeholder. Backend-only so far: E1/E2, E5 vision (used inside E8), E6 storage, E11
  rules (results shown on the E9 result screen). Not in the UI yet: E10 fallback, E12 dashboard
  data (consoles, visits, hospitals, review queue), E13 maps, alerts (E11-7).
- **Noted gap:** admin Overview still says "No assets registered yet" even when consoles exist;
  registered consoles and visits are only visible in the field app / database until E12. Offered to
  pull a minimal admin "Consoles + visits" list forward.

### R25 — "username and password of localhost:8081"
- **Answered (no code changes):** listed the Docker-stack accounts (users table): `stack.admin`
  (ADMIN; dashboard on :8080, the field app sends admins to the dashboard) and the field accounts
  created by e2e runs (`e2e.sales.<run>` / `e2e.field.<run>`, latest run `mw5uz5so`). Sales login
  checked (200). Passwords given in chat only; never written here.

### R26 — Login screenshot (localhost:8081 on desktop): "why is this design so pathetic, this is a production project, not a POC"
- **Cause (explained):** no field-app visual design was ever agreed (the approved "first prototype
  design" covers the admin dashboard only); field screens were built function-first with minimal
  plain CSS, and the phone layout (max 480 px column) is shown unchanged on desktop.
- **Did:** design proposal on a canvas (no app code changed): https://claude.ai/artifact/GPNLFZCCTf2Gq264kZzUvs
  — desktop sign-in (split brand panel + form), phone sign-in, home, verify "check details" (was-markers,
  condition chips, sticky primary action), result (status hero + reasons + checks passed). Navy/teal
  kept; Plus Jakarta Sans headings + Inter body (self-hosted when implemented, CSP); ≥ 48 px targets.
- **Waiting on owner:** approve / change the direction; client logo artwork. On approval: new board
  task(s) for the field-app restyle (all screens incl. registration, tag page, device check, error
  screens) + admin dashboard polish, then implement with tests/e2e unchanged in behaviour.

### R27 — "approved, similarly check admin and improvise that"
- **Board:** added E7-5 (field visual design) and E12-14 (admin polish) → in progress → **done**.
- **Field app:** `@fontsource-variable/plus-jakarta-sans@5.3.0` (OFL, self-hosted) in both apps;
  `styles.css` rewritten on the approved tokens; `pages/common/icons.tsx` (inline SVG icons + BrandMark);
  `common/ui.tsx`: `Shell` (header with step progress, "Step n of N" kept), `ResultScreen` (status
  banner), `ListCard`; Login (split layout), Home (brand header, account menu with Sign out, closes on
  Escape / outside tap), TagPage/Register/Verify/DeviceCheck/Offline/RouteError restyled; GpsStatus tones
  (found = green, approximate = amber) with icons; verification "Checks passed" list (`PASS_TEXT`),
  changed fields get an amber border. Behaviour unchanged.
- **Admin:** BrandMark (same mark), theme (navy sider, dark menu, 64 px rows), split Login, AppLayout,
  Overview tiles (tag totals by status; active sales/engineer totals, admin only; `useUsers(enabled)`),
  ⋮ icon action buttons. Removed the wrong "No assets registered yet" message.
- **Bug found by e2e:** the production build inlined a small font as a `data:` URI, blocked by CSP
  `font-src 'self'` → `assetsInlineLimit` in both Vite configs never inlines fonts.
- **e2e:** sign out via the account menu; 48 px check on Account + Sign out; synthetic verification
  camera scene made reliably sharp (it was flaky: sometimes judged blurry). 3 consecutive green runs.
- **Tests:** field 57 (+1 account menu, changed-field marker), admin 27 (+2 overview), API 234, vision
  58; `make build` ok; e2e 15/15; stack logs: 0 unmasked `/t/`, 0 signatures, 0 5xx.
- **Docs:** TECHNICAL_GUIDE (fonts row, visual design paragraph), MANUAL_TESTING (Part 6c look and feel;
  sign out step), progress.md.
- **Open:** client logo artwork (placeholder text only); Overview console/visit numbers wait for E12-1.


### R28 — "yes continue with next one now" (E10 "Can't tap NFC?" fallback)
- **Did:** E10 design proposed (no code): `/scan` for engineers (tips → scan console label barcode →
  last resort nearby list within 2 km with mandatory reason) feeding the same verification steps;
  APIs `GET /api/v1/consoles/by-serial/{sn}` (engineer/admin, minimal fields, audited, gateway rate
  limit) and `GET /api/v1/consoles/nearby` (≤ 20, ≤ 2 km, region-scoped, audited); `POST /visits`
  accepts label-scan (asset id + label photo, server re-reads the barcode) and manual (asset id +
  reason); migration adds `visits.serial_match`. Scoring: label scan confirmed → NEEDS_REVIEW (tag
  needs replacing), serial mismatch → EXCEPTION, manual → ≥ NEEDS_REVIEW, ≥ 2 manual in 7 days (same
  engineer or console) → EXCEPTION.
- **Waiting on owner:** 4 decisions (server-side serial proof; label scan = needs review; 2 km /
  region / 20; pull repeated-manual rule into E10). Board unchanged (design only).
- **Note:** `docs/PRODUCTION_PLAN.md` (plan §2b) still missing from the repo; design follows the brief.

### R29 — "go" (E10 design approved with all 4 recommendations)
- **Decisions:** server proves the label serial; label scan → NEEDS_REVIEW (tag needs replacing);
  nearby = 2 km, region-scoped, 20 max; repeated-manual rule pulled from E11-7 (≥ 2 in 7 days per
  engineer or console → EXCEPTION, settings `anomalies.window_days` / `max_manual_entries`).
- **Backend:** `app/modules/consoles/` (by-serial, identify, nearby; audited `console.lookup` /
  `console.nearby`); `registrations.service.read_label` extracted (prefill + identify + visits share it,
  one vision read per photo); `VisitCreate` identification by `entry_method` (validator: exactly one);
  visit service `_identify` / `_label_check` / `_manual_counts`; rules `entry_method`, `manual_entries`,
  `serial_matches`; `VerificationRules` manual settings; migration `0006_visit_serial_match.py`;
  nginx zone `console_lookup` 30r/m burst 10 on `/api/v1/consoles/`; `make openapi`.
- **Field app:** `pages/verify/VerifyFlow.tsx` (shared steps; `VerifyPage` = tag resolve + flow);
  `model.ts` `Identification`, `draftKey`, per-method request fields, `PASS_TEXT.entry_method`;
  `pages/scan/{api.ts,ScanPage.tsx,scan.test.tsx}`; route `/scan`; Home row (engineers); TagPage
  "Scan the console label instead" on unknown/revoked tags. Bug fixed: live barcode reading kept in a
  ref (scan + registration) so a reading just before the shutter isn't lost.
- **Tests:** API 266 (97.9%; +11 rule, +8 visit fallback, +12 consoles), field 66 (+8), e2e 17/17 (+2:
  fallback on the real stack with server-side label read; gateway rate limit). Stack DB shows the
  MANUAL visit with reason, no tag; logs clean.
- **Docs:** TECHNICAL_GUIDE (3 endpoints, visits row, fallback flow, 2 rule rows), MANUAL_TESTING
  Part 6d, progress.md. **Board:** E10-1..4 done; sprint text updated (repo + live).


### R30 — "yes continue with E11"
- **Did:** E11 design proposed (no code): alert generation in the visit transaction (rule → type /
  severity map, new type CONDITION_REPORTED, one open alert per console per type with occurrences,
  MULTIPLE_ANOMALIES rollup at `anomalies.max_exceptions` 3 in 7 days per console or engineer),
  registration flags → alerts, daily overdue command (60 days, auto-resolve on next visit), alert
  actions API (list/detail with evidence, acknowledge, assign, resolve/dismiss with note, accept
  floor/room change, approve relocation; audited; viewer read-only); E11-2/4/9 via refusal test matrix,
  existing checks and full rule tests.
- **Waiting on owner:** 5 decisions (pull E12-9 alerts inbox UI; grouping per console+type; console →
  Verified when its last alert is resolved/dismissed; daily overdue at 60 days; registration flags →
  alerts). Email/SMS notifications out of scope (client to choose a provider). Board unchanged.

### R31 — "yes looks good; any open-source API for email/SMS alerts? set that up too; document everything"
- **Decisions (E11 design, all 5 recommendations):** E12-9 alerts inbox pulled into E11; one open
  alert per console per type; console → VERIFIED when its last open alert is resolved/dismissed;
  daily overdue check at 60 days, auto-closed by the next visit; registration flags → alerts.
- **Email/SMS choice (researched current docs):** email = SMTP with the Python standard library (any
  relay; no SDK), **Mailpit v1.32.0** (MIT) as the local inbox; SMS = adapter for **SMS Gateway for
  Android** (Apache-2.0; cloud / self-hosted / on-phone; `POST …/3rdparty/v1/messages`, Basic auth,
  `{"textMessage":{"text"},"phoneNumbers":[]}`). India DLT caveat documented as a client decision.
- **Backend:** migration `0007_alerts_notifications.py` (alert type CONDITION_REPORTED, `notifications`
  outbox); `app/modules/alerts/{generation,service,schemas,router}.py`; `app/modules/notifications/
  {channels,service}.py` (outbox, SKIP LOCKED dispatcher, retries 1m/5m/30m/2h then FAILED, in-process
  loop started in `main.py` lifespan only when a channel is configured); hooks in visits (raise +
  auto-close overdue) and registrations (flags → alerts; flush inside the try so duplicate serials still
  map to `serial_already_registered`); `rules.setting` made public; `VerificationRules.max_exceptions`,
  `overdue_after_days`; config `GEO_ADMIN_BASE_URL`, `GEO_NOTIFY_INTERVAL_SECONDS`, `GEO_SMTP_*`,
  `GEO_SMS_GATEWAY_*` (prod: TLS / https enforced); CLI `flag-overdue`, `send-notifications`,
  `test-notification` (command table in `main()`); `make openapi`.
- **Infra:** compose `mailpit` service (127.0.0.1:8025 inbox, 127.0.0.1:1025 SMTP, read-only, no caps),
  API env defaults to Mailpit; `.env.example` documents production SMTP/SMS.
- **Admin UI:** `pages/alerts/{queries.ts,AlertsPage.tsx,AlertDrawer.tsx,ToneTag.tsx,alerts.test.tsx}`;
  route `/alerts` (`?alert=<id>` deep link used in emails); sidebar Alerts with open-count badge;
  Overview *Open alerts* tile (keyboard-reachable link).
- **Tests:** API 297 (+15 alerts, +13 notifications, +3 CLI), admin 33 (+6), e2e 19/19 (+2:
  `e2e/alerts.spec.ts` in project `admin-alerts` depending on `field-mobile`; checks the Mailpit inbox and
  approves a relocation with evidence). Fixes found: test cleanup must delete `notifications` (replica
  mode skips FK cascades); late-suite sign-in rate limit needs a longer test timeout.
- **Verified on the stack:** 12 alert emails SENT and visible in Mailpit (content checked), alert
  resolved, 0 recipient addresses / tag links / signatures / 5xx in logs.
- **Docs:** new `docs/notifications.md` (runbook); TECHNICAL_GUIDE (alerts + notifications tables,
  7 endpoints, data model, config, CLI, docs index); MANUAL_TESTING Part 6e; deployment.md (daily
  `flag-overdue`, notifications checklist item 11); README (Mailpit URL); progress.md.
- **Board:** E11-2, E11-4, E11-7, E11-8, E11-9, E11-10, E11-11 (new), E12-9 → done; sprint text updated
  (repo + live). Totals 68 done, 2 blocked, 42 to do.
- **Open (client):** SMTP relay + sender domain; SMS route (DLT). Email/SMS stay off in production until
  configured.

### R32 — "have you updated WORKLOG.md as instructed, so you can recover context after compaction?"
- **Checked honestly:** the request log was complete (R1–R31), but §1 *Current state* was stale
  (header said R23, "Sprint 2", old next steps, old test numbers, old VM size and server list) and
  the decisions of E8–E11 and the redesign lived only in the request log.
- **Fixed:** rewrote §1 (true state, next step, blockers, last gates, gaps, owner items); added
  **§2 Feature map** (every feature, where it lives, epic; migrations list); consolidated **§3
  Fixed decisions** (brief, E4, audit, E8, E9, design, E10, E11, notifications); renumbered sections;
  added a "read in this order" note at the top; updated environment notes (VM 6 GB/7 CPU, Docker
  stack URLs incl. Mailpit, running servers, e2e command; no secrets).
- **No code changes; board unchanged.**
- **Going forward:** every reply updates §1 (rewrite) and appends to §8; new decisions also go to
  §3 and new features to §2 in the same reply.

### R33 — "what next?"
- **Recommended E12** (dashboard data) before E13 maps (maps build on console data). Proposed design:
  Pass A now = Consoles list (filters in URL, sort, E1-7 sort helper), Console detail (identity,
  record, status, open alerts, History tab with visits + photos, Audit tab; coordinates until E13),
  Visits page + per-engineer activity, Overview real numbers (status mix, % verified in 60 days,
  overdue, visits per week/month, share without tag, needs-attention list, recent visits) =
  E12-1/2/3/5/7/8/10 + E1-7. Pass B later = E12-4 CSV exports, E12-11 settings UI, E12-12 hospitals
  import, E12-13 polish.
- **Decisions asked (recommendations):** split A/B; viewers see all consoles read-only; admin can
  edit console details and retire with reason (audited; retired console's tag stops verifying);
  overdue = no visit in 60 days (same setting as alerts).
- No code changes; board unchanged.

### R34 — "yes it was old, I refreshed and it landed now, let's continue further" / "continue now"
- **Explained:** the admin tab predated the `/alerts` route; Vite hot-updated the sidebar but the
  router keeps the route list from page load, so a refresh was needed. Not possible on the Docker
  stack / production. Verified `/alerts` in a fresh browser.
- **Taken as go on E12 Pass A** with the 4 recommendations (see §3). Board (repo file): E12-1, E12-2,
  E12-3, E12-5, E12-7, E12-8 (note: map with E13; edit + retire included), E12-10 → in progress;
  E1-7 stays done (sort helper built inside E12-2); sprint "Sprint 4: E12 dashboard data, Pass A".
- **Live board write failed:** the account changed; the new login can't access the board artifact
  (owner must sync from `docs/progress-board.json`).
- **Backend written (lint + mypy clean, tests not run yet):**
  - `app/core/sorting.py`: `apply_sort(stmt, "field" | "-field", allow-list, default, tiebreak)`,
    NULLs last, 422 on unknown fields.
  - `app/modules/visits/queries.py`: `VisitRow` (console, engineer, outcome, how identified,
    distance, problems, optional photos), `visit_rows()` batch loader, `list_visits()` with filters
    (status, type, entry method, engineer, console, date range) + sort; `GET /api/v1/visits`
    (ADMIN/VIEWER) added to the visits router.
  - `app/modules/assets/`: `GET /assets` (q serial/hospital/city, status (retired hidden unless
    asked), hospital, region, overdue; sort serial/status/hospital/last_verified/last_visit/
    registered/alerts; open-alert count + active tag in SQL), `GET /assets/{id}` (identity, record,
    effective radius, tags history, registered by, visits total), `GET /assets/{id}/visits` (with
    photos), `GET /assets/{id}/audit`, `PATCH /assets/{id}` (admin; only sent fields; audited),
    `POST /assets/{id}/retire` (admin; reason; dismisses open alerts; audited).
  - `app/modules/stats/`: `GET /stats/overview` (status mix, verified within the overdue period
    and %, overdue, visits 7/30 d, outcomes, without-tag share, registrations, 8 recent visits) and
    `GET /stats/engineers?days=30` (per active engineer: visits, outcomes, without tag, last visit).
- **Interrupted** while running the full API test suite (result unknown; rerun first).

### R35 — "you check WORKLOG.md to know the progress and context"
- **Found:** the log stopped at R33; R34's go-ahead, decisions and partial E12 work were not
  recorded. Fixed: §1 rewritten (mid-task status, exact next steps, live-board access problem), §3
  gained the E12 Pass A decisions, R34 + R35 added.
- **Working rule adopted:** during long tasks, update this file at each milestone (after the
  design is approved, after backend, after tests, after UI), not only at the end, so an
  interruption or compaction never loses work in progress.

### R36 — "yes" (carry on with E12 from the test run)
- Full API suite rerun: 297 passed (no regressions from the new modules).
- Wrote `services/api/tests/test_dashboard.py` (12 tests: list search/filters/sort/overdue/
  region/hospital, alert counts + sort, detail/history/audit, admin edit (only sent fields,
  audited once, validation), retire (alerts dismissed, visits refused, edit refused), roles matrix,
  visits list filters + sort, overview + engineer stats, empty overview).
- **Bug found and fixed:** edit/retire returned 500 (`MissingGreenlet`): after commit the console's
  server-set `updated_at` was expired and read lazily. `_asset()` now loads with
  `populate_existing=True`.
- Results: 309 passed, coverage 98%, ruff + mypy clean; `make openapi` regenerated the client.
- Board: unchanged (E12 Pass A tasks stay in progress until the UI is done).
- **UI milestone (same request):** Consoles list (URL filters: q, status, overdue, sort, page;
  sortable columns; overdue tag; alert badge → alerts search), Console detail (cards, History
  timeline with photos, Audit trail table, admin Edit drawer + Retire modal with reason), Visits page
  (All visits filters: outcome, method, date range, engineer; Engineers tab 7/30/90 days, click →
  filtered visits), Overview real numbers. tsc/eslint clean; existing admin tests 33/33.

### R37 — "continue" (after the owner interrupted the vitest run)
- Re-ran checks: prettier, tsc, eslint clean. vitest: 1 failure in the new visits test (asserted the
  Engineer column, which is hidden on narrow screens by design); assertion removed. Admin vitest
  **42/42** (+9: consoles 6, visits/overview 3).
- Note: macOS has no `timeout` command; don't wrap test runs with it.
- **Finished (same request):** fixed sidebar highlight for Consoles/Visits (an earlier text edit had
  silently not applied after a formatter rewrap; test added); Overview "Verified recently" wording
  (a successful visit within 60 days, which can coexist with later exceptions); KPI row fits 5
  tiles. Checked the screens on the rebuilt stack with real e2e data (screenshots).
- **e2e:** new admin dashboard test (newest console → history with photos → edit exact location →
  audit trail → Visits + Engineers). First full run failed at sign-in after a gateway 429; reproduced
  intermittently → open item for E14; `e2e/alerts.spec.ts` now signs in once (`beforeAll`) for all
  admin tests and holds the dashboard test (`e2e/dashboard.spec.ts` merged in). Result **20/20**.
- **Gates:** `make test` exit 0 (API 309, admin 42, field 66, vision 58, api-client 22, ui 12),
  `make build` exit 0, stack rebuilt, e2e 20/20, logs clean.
- **Docs:** TECHNICAL_GUIDE (9 endpoint rows, admin dashboard paragraph, sort syntax),
  MANUAL_TESTING Part 6f, progress.md (Sprint 4 section + open item).
- **Board (repo file):** E12-1, E12-2, E12-3, E12-5, E12-7, E12-8, E12-10 → **done** (75 done, 2
  blocked, 35 to do). Live board needs the owner's sync.

### R38 — "have you updated the board and logged everything in the worklog?"
- **Verified (not from memory):** `docs/progress-board.json` = 75 done, 2 blocked, 35 to do; E12-1/2/3/
  5/7/8/10 done (2026-11-09); sprint text updated. WORKLOG §1 current (R37 finished), §2 has the
  Consoles/Visits/Overview rows, §3 has the E12 Pass A decisions, R34–R37 logged.
- **Live board:** retried; still not accessible from this session's login ("public artifact from
  outside the user's organization"). Nothing written. Owner must sync it from the repo file.
- No code changes.

### R39 — "I am switching account back; give me a master prompt about the progress and what to refer to"
- Owner is switching the session back to the original account (so the live board becomes writable).
- Gave a hand-over prompt for the next session: read this file first (§1→§4, last entries of §8),
  then `CLAUDE.md`; first job = sync the live board from `docs/progress-board.json` (all task
  statuses changed since E11: E12-1/2/3/5/7/8/10 done, E10/E11 tasks done, E7-5, E12-14, E11-11, E12-9
  done; sprint text), then report and ask E12 Pass B vs E13 (design first).
- No code changes.

### R40 — Hand-over prompt pasted after switching back to the original account
- Account is the original one again; the live board is writable.
- **Board sync:** read all 112 board tasks and `meta/board`; compared with `docs/progress-board.json`.
  Only differences: E12-1, E12-2, E12-3, E12-5, E12-7, E12-8, E12-10 (todo → **done**, notes from the
  JSON) and `meta/board` (sprint "Sprint 4: E12 Pass A done; next: E12 Pass B … or E13 maps",
  updated 2026-11-09). One atomic batch of 8 writes. Board now matches the repo file: 75 done,
  2 blocked (E1-13, E4-6), 35 to do.
- No code changes. **Next:** owner chooses E12 Pass B or E13 maps (design first).

### R41 — "first verify if everything is completed as per plan till now, run e2e, then begin the next task"
- **Plan audit (board vs code):** E1–E12 complete except the agreed exclusions: E0 (client/PM
  discovery, owner's), E1-13 + E4-6 (blocked by owner's choice), E12-4/6/11/12/13 (Pass B + console map,
  deferred in R34). Evidence checked: all 45 promised API endpoints for E3/E4/E6/E8–E12 present in the
  OpenAPI spec; vision /v1/quality|decode|ocr|label; 8 CLI commands; 7 compose services; field routes
  (/login, /t/:token, /register, /verify, /scan, /check) and admin routes (users, tags, alerts,
  consoles, consoles/:id, visits); migrations 0001–0007; test files API 17, vision 4, field 6, admin 7,
  e2e 3. Docs present except the owner's `PRODUCTION_PLAN.md` / `TASKS.md`.
- **Drift:** `alembic check` clean; `make openapi` produced an identical client.
- **Gates:** `make test` exit 0 (API 309 / 98%, vision 58 / 98.5%, field 66, admin 42, api-client 22,
  ui 12); `make build` exit 0; stack up to date; `make e2e` **20/20**; logs clean.
- **Next task:** E13 maps design proposed (see R41 reply); waiting for "go".

### R42 — "go" (E13 maps design approved with the 3 recommendations)
- Decisions recorded in §3. Board (repo file): E13-1, E13-2, E13-3, E12-6 → in progress (E13-3 note:
  admin-only map wrapper in apps/admin-web); sprint text updated.
- **Plan:** tiles + gateway → shared map component → Overview / Consoles map / console detail / alert
  maps → geocoding helper → tests + e2e → docs → board.
- **Milestone 1 (tiles + gateway + libraries):**
  - `scripts/get-pmtiles.sh` (`make tools`): pmtiles CLI v1.31.2 (BSD-3) into git-ignored `tools/pmtiles/`,
    SHA-256 verified against GitHub's published digest (Mac/Linux, arm64/x86_64). The binary is 55 MB
    (I had estimated ~10 MB).
  - `scripts/build-tiles.sh` (`make tiles`): extracts from the newest Protomaps daily build; default
    Maharashtra z0–14 → `infra/tiles/basemap.pmtiles` = **285 MB** (built from build 20261108,
    Protomaps basemap v4.15.2); production `TILES_AREA=india TILES_MAXZOOM=15` ≈ **5.3 GB** (z14 ≈ 2.5 GB).
    Measured with `--dry-run`.
  - Gateway: `infra/nginx/snippets/tiles.conf` (admin site only, GET/HEAD, range requests, `application/
    vnd.pmtiles`, 1-day cache, gzip off); compose mounts `./tiles:/srv/tiles:ro`. Verified on the
    rebuilt stack: 206 with Content-Range out of 285488228 bytes; field site doesn't serve tiles;
    POST 403. (First rebuild hit a Docker Hub DNS timeout; retry worked.)
  - admin-web deps (exact): leaflet 1.9.4 (BSD-2), protomaps-leaflet 5.1.0 (BSD-3),
    leaflet.markercluster 1.5.3 (MIT), @types/leaflet 1.9.21, @types/leaflet.markercluster 1.5.6;
    `pnpm audit --prod` clean.
  - **Next:** API (map points endpoint; visit lat/lng in history), geocoding helper, map component and
    the 4 maps, tests, e2e, docs, board.
- **Milestone 2 (API):** `GET /api/v1/assets/map` (same filters as the list; consoles with a recorded
  position; id, serial, status, lat/lng, overdue, open alerts, hospital name; capped at 5,000 with
  `truncated`; declared before `/assets/{id}`); `VisitRow` gained `lat`/`lng`; E13-2 address lookup:
  `app/core/geocode.py` (Nominatim, server-only, ≥ 1 s between requests per process, identifying
  User-Agent `GEO_GEOCODER_USER_AGENT`, `GEO_GEOCODER_URL` (empty = off), country India, results incl.
  misses cached in `geocode_cache`, migration **0008**), `POST /api/v1/hospitals/geocode` (admin;
  503 `geocoder_unavailable`). `tests/test_maps.py` 11 tests; API 320 passed, 98%; `make openapi` done.
  **Next:** map component + Overview/Consoles/console/alert maps, vitest, e2e, docs, board.
- **Milestone 3 (UI):** `apps/admin-web/src/components/map/` — `ConsoleMap.tsx` (Leaflet + protomaps-leaflet
  basemap from `/tiles/basemap.pmtiles`, maxDataZoom 14, OSM + Protomaps attribution, status-coloured
  circle markers, optional markercluster, allowed-distance circles, popups built from text nodes,
  fits to content, labelled region), `LazyMap.tsx` (map code loaded on demand), `markers.ts`. Maps on:
  Overview (clustered, click → console), Consoles (List/Map switch, `?view=map`, same filters, cap
  note), Console detail (recorded position + allowed-distance circle + latest visits), Alert drawer
  (recorded vs visit position + circle). API: alert `record.effective_radius_m`. Dev server plugin
  serves `/tiles/*.pmtiles` with ranges (verified 206). Test setup mocks the lazy map for page tests;
  `ConsoleMap.test.tsx` uses real Leaflet (only the canvas renderer stubbed). Admin vitest 47/47.
  **Next:** visual check on the rebuilt stack, e2e for maps, full gates, docs, board.
- **Milestone 4 (verify + docs, done):** full gates: `make test` exit 0 (API 320 / 98%, vision 58,
  field 66, admin 47, api-client 22, ui 12); `make build` exit 0 (map chunk ~89 KB gzip, loaded only
  where a map is shown); stack rebuilt; `make e2e` **21/21** (new test: tiles are 206 byte ranges
  from our own server, tiles render, OSM credit, no third-party requests, consoles map view, console
  detail map); logs clean. Docs: TECHNICAL_GUIDE (endpoints, maps section, `geocode_cache`, config
  `GEO_GEOCODER_*`, `make tools`/`make tiles`), MANUAL_TESTING Part 6g, deployment.md (items 12–13:
  all-India tiles, Nominatim contact + egress), README, progress.md. Board: E13-1, E13-2, E13-3,
  E12-6 → done. Measured: local Maharashtra z0–14 file 285 MB (my earlier ~10 MB guess was wrong);
  all India z15 ≈ 5.3 GB. **Open:** hospital import UI (E12-12) will call the geocoder.

### R43 — "go" (after E13; owner didn't name an option)
- Took **E12 Pass B** (first in task order; E14 comes after). Remaining E12: E12-4 exports, E12-11
  settings UI, E12-12 hospitals import, E12-13 export buttons + empty/loading/error states.
- Read the current code: settings live in `app_settings` (keys geofence, location, image_quality,
  anomalies, verification, asset_models, notifications; read through `app/core/rules.py` with
  defaults); hospitals have list/add/edit/geocode endpoints; there's no export code and no XLSX library.
- Sent the design (exports CSV, settings screen, hospital import with lookup + map review, polish)
  with 3 decisions to confirm. **Waiting for "go"**; no code changed.

### R44 — "go" (E12 Pass B design approved with the 3 recommendations)
- Decisions: CSV only (no XLSX); "extra fields" split out to new task **E12-15** (ask the client);
  hospital import updates matches on name + city and never deletes.
- Board: E12-4, E12-11, E12-12, E12-13 → in progress; E12-15 added (todo); sprint text updated
  (repo JSON + live board). `docs/TASKS.md` is still missing from the repo, so E12-15 is only on the board.
- Plan: exports → settings → hospitals + import → polish → tests + e2e → docs → board.

- **Milestone 1 (exports, done):** `app/modules/exports/` — `GET /api/v1/exports/{consoles,visits,alerts}.csv`
  (Admin + Viewer; same filters/sort as the lists; counted first, refused over 100,000 rows with
  422 `export_too_large`; streamed in 1,000-row batches from the export's own session; UTF-8 BOM
  for Excel; IST times; cells starting `= + - @` tab/CR prefixed with `'` (CSV injection); audit
  `export.<list>` with row count + filters, committed before streaming; log line without row data).
  Alert export "Engineer" = alert's person, else the engineer of the visit that raised it.
  `tests/test_exports.py` 8 passed. `make openapi` done. Admin: `components/ExportButton.tsx`
  ("Download CSV" on Consoles, Visits, Alerts; fetch with the sign-in header → blob → download;
  success toast with row count; refusal shown). consoles vitest 8/8. **Next:** settings screen.
- **Milestone 2 (settings, done):** `app/modules/settings/` — `GET /api/v1/settings` (values in force
  via the same loaders the rules use) and `PUT /api/v1/settings` (only the sections given; ranges
  validated, e.g. allowed distance 10–5,000 m, brightness min < max, REF list tidied/deduped; merged
  into the stored JSON so hidden fields like `duplicate_phash_distance` stay; audit
  `settings.updated` per changed key with old→new compared to the values in force; admin only).
  Sections: geofence, location, photos (image_quality), anomalies, verification, console_models
  (asset_models), notifications. **Fix found on the way:** registrations used a hard-coded 50 m
  weak-GPS limit and ignored the setting; now they read it (dead `LocationRules` removed; new test).
  Admin: `/settings` page (5 cards, each saved on its own, "Undo changes", last changed by/when;
  sidebar item for admins). Tests: `test_settings.py` 14, registrations +1, settings vitest 3.
  **Next:** hospitals page + import.
- **Milestone 3a (hospital import API, done):** `app/modules/hospitals/importer.py` —
  `POST /api/v1/hospitals/import/check` (`{csv}` ≤ 1 MB, ≤ 2,000 rows; parsed server-side with
  Python csv: BOM, quotes, blank lines; flexible column names; per row new / update / unchanged /
  error with plain messages, line numbers, `changes`, `has_position`; duplicate rows in the file
  flagged; unknown columns listed) and `POST /api/v1/hospitals/import` (reviewed rows; re-validated;
  one transaction; match name + city case-insensitively, never renames, empty cells never erase,
  matched pending hospitals become ACTIVE; audit per hospital with `via: import`; nothing deleted;
  race → 409 `hospital_exists`). `pincode` now exposed on hospitals (out/update). Tests:
  `test_hospital_import.py` 11. `make openapi` done. **Next:** Hospitals page + import screens.
- **Milestone 3b + 4 (hospital screens + polish, done):** `/hospitals` (admin; search, status
  filter, List/Map, Approve pending, Edit drawer incl. PIN and coordinates in pairs, "Import
  hospitals") and `/hospitals/import` (upload CSV ≤ 1 MB read in the browser → server check →
  counts, unused columns, per-row action/errors → "Find positions" one by one with progress +
  Stop (geocoder outage → warning, keep going) → map of found rows, typed lat/lng, Skip → "Import N
  hospitals" → result). Dragging dots on the map was **not** built (typing coordinates instead).
  Sidebar: Hospitals + Settings for admins. Polish (E12-13): shared `components/states.tsx`
  (`LoadError` with "Try again", `EmptyText` with "Clear filters") applied to Overview (stats
  error banner), Consoles, Console detail (+ History / Audit tabs, which showed nothing on error),
  Visits (+ Engineers), Alerts (+ drawer), Tags, Users. Admin vitest 57/57.
  **Next:** full gates, rebuild stack, e2e for export / settings / import, docs, board.
- **Milestone 5 (verify + docs, done):** `make test` exit 0 (API 354 / 98%, vision 58, field 66,
  admin 57, api-client 22, ui 12); `alembic check` clean; `make build` exit 0; stack rebuilt.
  First e2e run: 23/24 — the hospital import returned 500 *after saving*: its log line used the
  key `created`, reserved in Python log records (`KeyError`). Unit tests missed it because INFO
  logs weren't emitted; fixed (keys `rows_created` …), regression test captures the log line, and
  a scan found no other reserved keys in the API. Re-run: **24/24** (new: CSV download, Settings
  change and revert, hospital import + list). Logs clean (0 5xx, 0 unhandled, 0 tag URLs, 0
  signatures, 0 emails). Playwright artifacts deleted. Docs: TECHNICAL_GUIDE (endpoints, Pass B
  section), MANUAL_TESTING Part 6h, progress.md. Board: E12-4, E12-11, E12-12, E12-13 → done.
  Not built from the design: dragging map dots in the import review (coordinates are typed).


### R45: "why E12-15 (extra fields) is not yet started?"
- Answered: it was split out of E12-11 on purpose (my recommendation 2 in the R43 design,
  approved with "go" in R44) because it is a bigger feature and its requirements are the client's
  call. Offered to design it now, or to wait for the client's answers. No code or board changes.

### R46: "ok lets take this in end, now lets begin with next task"
- E12-15 (extra fields) moved to the end of the plan (board note updated, still todo).
- Next in order: **E14 hardening**. Reviewed what exists: CSP + security headers per app,
  `server_tokens off`, gzip, per-route rate limits (sign-in 10/min, tags 30/min, API 20/s), body
  limits, non-root read-only gateway, non-root API image, pip-audit + `pnpm audit --prod` in CI,
  tokens masked in logs, users endpoints admin-only (viewers never receive mobiles/emails).
  Gaps: TLS/HSTS config, admin IP allowlist, container scanning (Trivy), secret handling docs/checks,
  ASVS L1 review, data retention, the open sign-in-after-429 item. Sent the E14 design; **waiting
  for "go"**; no code changed.

### R47: "go" (E14 design approved with the 3 recommendations)
- Decisions: admin IP allowlist built but off by default; retention: sent notifications 90 days,
  expired sessions 30 days, visit photos/visits kept (client question); Trivy + gitleaks downloaded
  into git-ignored `tools/` (checksum-verified) for a local run, CI runs them too.
- Board: E14-1…E14-6 → in progress; sprint "Sprint 5: E14 security hardening".
- Plan: E14-1 → E14-2 → E14-3 → E14-6 → E14-4 → E14-5, docs, board.

- **Milestone 1 (E14-1 gateway, done):** nginx split into shared app snippets
  (`snippets/admin-app.conf`, `field-app.conf`) + site files: `sites/http.conf` (in the image, local
  / behind a TLS load balancer) and `sites-tls/tls.conf` (mounted by new
  `infra/docker-compose.tls.yml`: HTTP→HTTPS 301, 8443 with SNI per host, TLS 1.2/1.3 Mozilla
  intermediate, unknown hosts rejected at handshake, HSTS 2 years via `$hsts`, empty on HTTP).
  Admin IP allowlist: `geo $admin_ip_allowed` from `allowlist/admin.conf` (default allow-all;
  `admin.example.conf` shows the restrictive form; mount with `ADMIN_ALLOWLIST_FILE`). Verified
  locally with self-signed certs on test ports 18080/18443: redirect, HSTS on pages + API, TLS 1.1
  refused, unknown host refused, allowlist → admin 403 / field 200; stack restored to HTTP after.
  Found + fixed: duplicated headers on API responses (`nosniff, nosniff`) → gateway hides the API's
  copies. New e2e: security headers on page, hashed file, API 401/404, SPA route, field app.
  `scripts/check-gateway.sh` / `make check-gateway`: `nginx -t` for both modes.
  **Next:** E14-2 input limits + auth coverage tests.
- **Milestone 2 (E14-2 input limits, done):** `tests/test_security_guards.py`: (1) calls every
  operation in the OpenAPI schema without a token → all 401 except the 5 public ones (health ×2,
  login, refresh, logout); (2) walks every request body / query / path schema → every string has a
  max length (or enum / bounded format / anchored pattern) and every list a max size. Found + fixed:
  `sort` on /assets and /visits, items of `allowed_ref_numbers`. New `BodyLimitMiddleware`
  (innermost; `GEO_MAX_REQUEST_BYTES`, default 2 MB): refuses a too-large Content-Length before
  reading and cuts off chunked bodies → 413 `request_too_large`. **Real bug found:** the gateway's
  1 MB body limit would have refused a full-size hospital import (1 MB CSV is > 1 MB as JSON) →
  import routes now allow 2 MB at the gateway (verified: 1.5 MB → passes to API on import, 413
  elsewhere; > 2 MB → 413). (FastAPI 0.162 nests included routers, so the guard uses the OpenAPI
  schema + real requests instead of internals.) **Next:** E14-3 secrets.
- **Milestone 3 (E14-3 secrets, done):** production/staging start-up check extended (it already
  refused weak JWT / vision / storage secrets, `*` origins, insecure cookie, http tag domain): now
  also the development DB password, the dev storage key id, non-https CORS origins and a
  non-https admin URL; refactored into `_secret_problems` / `_address_problems` (tests use one
  `STRONG` config). Vision already refuses weak secrets in production. Images inspected: no secret
  env vars, no key/.env files (only public CA bundles). Root `.dockerignore` now also excludes
  `infra/tiles` (285 MB was sent to every gateway build), `tools`, test output, `.env*`, `*.pem`,
  `*.key`. **Next:** E14-6 retention + viewer personal-data test.
- **Milestone 4 (E14-6 personal data, done):** retention: `RetentionRules` (setting `retention`:
  sent/failed alert messages 90 days, sessions 30 days after expiry; pending messages, visits,
  photos, audit trail kept) → `app/modules/retention/service.py` `purge_expired` (audited
  `retention.purged` by the system, counts only) + CLI `purge-expired` (daily) + Settings card
  "Data retention" (7–3650 / 1–365 days). `tests/test_retention.py` 4. Viewer guard
  `tests/test_personal_data.py`: walks every viewer-readable GET (from OpenAPI, ids filled in) with
  an engineer who has email + mobile, a visit and an alert about them → no response contains the
  email or phone (names still shown). Masking wasn't needed: viewers never received contact details.
  **Next:** E14-4 scanning (Trivy, gitleaks).
- **Milestone 5 (E14-4 scanning, done):** `scripts/get-security-tools.sh` downloads Trivy 0.76.1 +
  gitleaks 8.30.1 into `tools/security` with pinned SHA-256 (checked advisories: Trivy's March 2026
  compromise affected 0.69.4 / old trivy-action; later path-traversal fixes ≤ 0.72; 0.76.2 skipped
  as only 4 days old). `scripts/security-scan.sh [secrets|images|all]` / `make security-scan`;
  `.gitleaks.toml` (default rules; allowlists with reasons: generated/vendored paths, git-ignored
  `.env` files, public `local-dev-*` placeholders + fixed test value); `.trivyignore` (empty).
  Verified a fake GitHub token is caught (exit 1) and passes once removed. **Trivy found 65
  HIGH/CRITICAL fixable issues in the gateway** (nginx 1.27 / Alpine 3.21.3) → base
  `nginx-unprivileged:1.30-alpine3.24` + `apk upgrade` (still uid 101) → 0. API and vision: 0.
  CI: new `security` job (gitleaks over full history, builds 3 images, `check-gateway.sh`, Trivy),
  using the same pinned binaries instead of third-party actions. **Next:** E14-5 ASVS L1 review.
- **Milestone 6 (E14-5 review + fixes, done):** `docs/security-checklist.md` (ASVS 5.0 L1, V1–V17,
  status per area with evidence; one claim corrected while checking: tag tokens are 128-bit).
  Fixes from the review: (a) passwords — common-password check (SecLists top 10k entries ≥ 10 chars,
  stored as SHA-256 in `core/common_passwords.sha256`) + company/product words; the "letters and
  numbers" rule removed (ASVS 5.0 6.2.5; passphrases allowed); admin forms' hints/rules updated;
  (b) the open sign-in item: gateway 429 is now JSON (`rate_limited`, `Retry-After: 10`) and the
  client's sign-in aborts after 20 s with "The server didn't answer in time" (api-client tests +2).
  Docs: deployment.md (TLS at gateway or LB + real_ip, allowlist, purge-expired job, "Rotating
  secrets", "Security checks"), TECHNICAL_GUIDE (security design, Hardening section, config
  `GEO_MAX_REQUEST_BYTES`, commands), MANUAL_TESTING Part 6i. Open (client): allowlist networks,
  visit/photo retention, production certs/host names, rotate staging secrets.
  **Next:** full gates.
- **Milestone 7 (full gates, in progress):** `make test` exit 0 (API 367 / 98%, vision 58, field 66,
  admin 57, api-client 24→25, ui 12); `alembic check` clean; `make build` exit 0; `make up`;
  `make check-gateway` OK; `make security-scan` OK (a new test value tripped gitleaks →
  changed the value, not the allowlist). e2e findings:
  1. field registration test failed: hospitals from my import e2e sat at the fake phone position
     and pushed the run's hospital out of the nearest list → field test now searches by name;
     import test uses Nagpur coordinates.
  2. **The open sign-in item, caught:** admin sign-in after a gateway 429 stays "loading" with no
     further request (twice in a row in full runs, not in a standalone repro). Traces showed the
     429 response arrived but the login never settled: the client's 20 s limit stopped at the
     response *headers*, and reading the *body* had no limit. Fix: the limit now covers reading
     the body (`withDeadline`), new test "a response whose body never finishes also gives up".
     Root cause of the stalled body itself not yet confirmed. e2e helper: 15 s response wait,
     retries, logs the button state (never the password) if no response.
  Playwright artifacts deleted after every run (a page snapshot contained the local test password;
  deleted immediately, never copied).
  3. Latest full e2e (after the body-deadline fix + rebuild): 24/24 once, then the same admin
     sign-in failure again (3 of the last 5 full runs). Logs clean (0 5xx, 0 unhandled, 0 tag
     URLs / signatures / emails). E14 stays in progress until e2e is reliably green.

### R48: "run the application locally rather than in containers? First tell me which is more optimal; check Activity Monitor"
- Measured: Mac 8 GB RAM, 7.1 GB used, **12.2 GB swap** (heavy pressure). Rancher Desktop's Lima VM
  ("Virtual Machine Service for limactl") holds 6.0 GB (VM sized 5.8 GB); inside it our 6
  containers use ~0.8 GB, plus a k3s Kubernetes cluster and `geo-s3-dev` (~0.3 GB). Local servers
  already running use little (Homebrew Postgres, Vite, uvicorn).
- Recommended: develop natively (≈ 1–1.5 GB total, seconds-fast reloads); start the containers
  only for production-like checks (gateway headers, rate limits, TLS config, e2e, security scan)
  before closing a task. Swap pressure may contribute to the intermittent sign-in hang.
- Asked the owner: (1) photo storage locally: SeaweedFS binary into git-ignored `tools/`
  (recommended) vs keep the `geo-s3-dev` container; (2) Rancher Desktop: stop / shrink to 2–3 GB +
  turn Kubernetes off / leave (it runs a k3s cluster that may belong to other work). No changes
  made; waiting for answers.

### R49: "go with the recommended approach of locally installing; run everything locally, free the space"
- `scripts/get-local-services.sh`: SeaweedFS 4.50 + Mailpit v1.32.0 (same versions as compose)
  into `tools/local`, SHA-256 from GitHub's release digests. `scripts/local-services.sh
  start|stop|status` (`make local-up` / `make local-down`): SeaweedFS S3 on 127.0.0.1:8333 (volume
  port moved to 8340, off the gateway's 8080; keys from the public dev placeholders via a 0600
  `.local-data/s3.json`), Mailpit SMTP 1025 / inbox 8025; data in `.local-data/` (git- and
  docker-ignored). Fixed a SIGPIPE exit (141) in the version checks.
- Stopped our containers (`docker compose stop`, volumes kept; `geo-s3-dev` stopped after copying
  its data → 14 photos readable natively). Stopped my stale API on :8011 (stack DB). Left alone:
  the owner's other project (genai-studio on :8000 + Vite) and Rancher Desktop's k3s.
- Native stack running and checked: API :8010 (`/readyz` 200), vision :8100, admin :5175 (tiles
  206), field :5174, Mailpit :8025, SeaweedFS :8333. Ours ≈ 0.7 GB total.
- **Not freed yet:** the Rancher Desktop VM still holds 6.16 GB (stopped containers don't return
  memory to macOS) and swap is still ~12 GB. Freeing it needs quitting Rancher Desktop or shrinking
  its VM; it also runs a k3s cluster → asked the owner. README "Run natively" added.

### R50: "quit rancher and check activity monitor"
- `rdctl shutdown`: Rancher Desktop and its VM stopped (k3s cluster stopped with it; Docker is off
  until Rancher Desktop is started again; `make up` needs it).
- Memory after: the 6.16 GB VM process is gone; "memory free" 31% → 55%; compressed 3.32 → 1.85
  GB; ~5.7 GB in use, mostly VS Code / Chrome / Claude. Swap still ~11.8 GB: pages other apps
  pushed out earlier; macOS releases them only when those apps touch or close them (quitting
  unused Chrome tabs / VS Code windows, or a restart, clears it).
- Native services re-checked after the shutdown: API, vision, admin, field, Mailpit, SeaweedFS all up.

### R51: "continue" (E14 on the native setup)
- Native e2e: `E2E_NATIVE=1` skips the 3 gateway-only tests (headers, gateway rate limit, field
  Permissions-Policy) with a reason; new dev-DB admin `e2e.native.admin@example.com` (password in
  the scratchpad only). Restarted the native API (it ran pre-E12-Pass-B code; no auto-reload);
  dev DB already at 0008.
- Found + fixed in the tests (exposed by React's development mode opening the camera twice): the
  fake camera returned one shared stream (stopped → black, duplicate, "blurry/too dark" photos) →
  a new stream per request; the "tag not working" test switched cameras by call count → explicit
  flag; plus wait for a real preview frame before taking a photo. Result: **21 passed, 3 skipped**;
  native API logs clean. Vite's dev proxy turns the API's early 413 into a 500 (dev only; nginx
  refuses oversized bodies itself).
- Web checks re-run green (api-client 25). Board: E14-1/2/3/4/6 → done; E14-5 stays in progress
  (open sign-in item). progress.md, README (native e2e command) updated.


### R52: "why is E14-5 showing in progress, isn't it done?"
- Explained: the ASVS review and its fixes are done, but the board rule is "done only when all
  checks pass" and the Docker-stack e2e still fails intermittently on the admin sign-in after a
  gateway 429 (4 of 6 runs), a bug found by this review. Offered: (a) debug it now (needs Rancher
  Desktop for that session) then mark done, or (b) split the bug into its own task (E14-7) and mark
  E14-5 done. No board change until the owner chooses.

### R53: "E15 and E16 are the final ones; unblock the blocked ones and resolve all tasks before E15"
- Listed the 10 open tasks outside E15/E16: E14-5 (sign-in bug), E12-15 (extra fields), E0-1…E0-7
  (discovery, UAT criteria, infra request, network decision, tag order, hospital list, label
  photos), E1-13 (staging host, blocked), E4-6 (real tags + tag domain, blocked).
- Grouped by who unblocks them; proposed order: E14-5 now; draft client documents (E0-2 UAT
  checklist, E0-3 infra request, E0-4 network note, E0-1 sign-off sheet) so all client questions go
  out together; then E12-15, E1-13, E4-6 as answers / tags arrive.
- Asked: (1) start Rancher Desktop to debug E14-5? (2) E12-15 defaults now or wait for client?
  (3) draft the client documents? No changes made.

### R54: "yes you can start rancher then complete the task, E0, E1, E4, E12, E14"
- Order: E14-5 (sign-in bug, needs Docker) → quit Rancher → E12-15 (design first, as always) →
  E0 documents → E1-13 / E4-6 as far as possible without the host / real tags (report honestly
  what still needs the client or physical items).
- **E14-5 done:** started Rancher Desktop; Docker Hub timed out on rebuild → started the existing
  (current) images with `--no-build`. Temporary diagnostics in the e2e sign-in helper (button HTML,
  console, auth requests; never form values). admin-alerts run + 3 consecutive full runs: **24/24
  each**, with **29 rate-limited (429) sign-ins on the admin host, all recovered**. The earlier
  failures coincided with heavy swapping (runs took 3.7 min vs ~1.7). Kept the app fixes (JSON
  429, 20 s limit covering the whole response) and the helper's light diagnostic; removed the
  temporary one. `check-gateway` + `security-scan` OK. Board: E14-5 → done (repo + live); E14 is
  complete. Rancher Desktop quit again; native services restarted and checked.

### R55: "go" (designs for E12-15, E0 documents, E1-13 kit, E4-6 status approved)
- Order: E12-15 → E1-13 deploy kit → E0 client documents → board (client/host/tag items marked
  "blocked: waiting for …" with notes).
- Board: E12-15, E1-13, E0-1…E0-4 → in progress.

- **E12-15 milestone 1 (API, done):** `app/core/extra_fields.py` (definitions from setting
  `extra_fields`, `for_form`, `check_answers` → one 422 listing every problem as `extra.<key>`,
  `labelled` answers); Settings section `extra_fields` (≤ 15 questions: key slug, label, type
  text/number/yes_no/choice, where registration/verification/both, required, active, options 2–20,
  min < max; unique keys); `GET /api/v1/settings/extra-fields?form=` for any signed-in user;
  `extra` on registration + visit bodies (≤ 15 answers, text ≤ 200) stored in `assets.extra` /
  `visits.extra` (no migration); `AssetDetail.extra` + `VisitRow.extra` with labels; CSV exports get
  a column per question. Tests: `test_extra_fields.py` 10 (+ personal-data walker given `?form=`;
  exports test now orders audit rows by id — it relied on unordered rows).
- **E12-15 done:** admin Settings card "Extra questions" (`ExtraQuestions.tsx` list editor +
  `questionForm.ts` sends only what each type uses; stable keys `q…`); console page shows
  registration answers, history shows visit answers. Field app: `pages/common/extraFields.ts`
  (`useExtraFields` with a localStorage copy of the definitions for offline, `extraProblems`,
  `cleanAnswers`) + `ExtraQuestions.tsx` inputs on registration "Where is it" and verification
  "Check details"; answers saved in drafts. **Found by e2e:** the yes/no chips didn't look selected
  (missing `choice-on`) → fixed + tested. Native API restarted with `--reload`. Tests: API 377
  (98%), admin 58, field 69; native e2e 21 passed + 3 skipped (verification test now sets an
  optional question via the API, answers it, checks the labelled answer, restores the list).
  Docs: TECHNICAL_GUIDE endpoint row, MANUAL_TESTING Part 6j. Board: E12-15 → done.
- **E1-13 kit (done; task blocked on the host):** `.github/workflows/deploy-staging.yml` (after CI on
  main or manual; skipped until var `STAGING_HOST`; builds 3 images → `ghcr.io/<owner>/geo-tagging-*:<sha>`;
  SSH with pinned known_hosts; copies compose/postgres/allowlist, keeps the server's `.env`, certs,
  `sites-tls`; registry token via stdin, not argv; `pull` + `up -d --no-build` (migrate first);
  HTTPS smoke: 200/200/401 + HSTS). `infra/docker-compose.images.yml` (registry images; Mailpit
  off on servers). `infra/.env.staging.example` (email off until a TLS relay: staging refuses plain
  SMTP like production). `scripts/provision-staging.sh` (Docker from Docker's repo, deploy user,
  ufw 22/80/443, key-only SSH, unattended upgrades, fail2ban). `docs/staging.md`. Validated: YAML,
  `bash -n` of every step, compose merge of the three files with dummy env (registry images, TLS
  ports/mounts, Mailpit excluded), gitleaks clean. Not run for real (no server). Board: E1-13 →
  blocked with that note. TECHNICAL_GUIDE doc index updated.
- **E0 client documents (written for Translumania):** `docs/client/README.md`, `open-questions.md`
  (12 items: tag domain, tag order spec matching the NFC guide, staging host, hospital list format,
  label photos, SMTP, SMS, network option, visit/photo retention, extra questions, accounts,
  acceptance), `discovery-workshop.md` (agenda + sign-off: roles, data collected, statuses, rule
  values as in Settings today), `uat-checklist.md` (7 areas, SOW column to fill at the workshop:
  the SOW/PRODUCTION_PLAN is not in the repo), `infrastructure-request.md`,
  `network-restriction.md` (recommend option A). Board: E0-1…E0-7 and E4-6 → blocked with what each
  waits for; sprint text updated (repo + live). Board: 90 done, 9 blocked, 14 to do (E15–E16).


### R56: "integrate a user journey guide (like Whatfix), or video/screenshot-driven process, for admin and service engineer"
- Sent a design: (1) in-app guided tours: admin with Ant Design's built-in `Tour` (no new
  dependency; welcome / handle an alert / set up the system), field app with driver.js (MIT,
  bundled) on home + first-time tip cards on the camera steps; replay from a Help menu; (2) `/help`
  pages in both apps with step-by-step screenshots generated automatically by a Playwright script
  (`make guides`) + printable PDFs in `docs/guides/`; (3) optional captioned videos via Playwright
  (WebM without installs; MP4 needs ffmpeg → ask).
- Recommended: 1 + 2 now, videos later; include the sales journey; WebM first. Waiting for "go";
  no code changed. Owner will look at the blocking client items meanwhile.

### R57: "yes follow the recommended approach only"
- Scope: guided tours (admin: AntD Tour; field: driver.js + first-time tips) + Help pages with
  auto-generated screenshots + PDF guides, for admin, engineer and sales. **No videos.**
- New board tasks: E7-6 field guidance, E12-16 admin tours, E12-17 help pages + screenshots + PDFs
  (`docs/TASKS.md` still missing from the repo, so board only). Sprint 6.

- **E12-16 admin tours (done, pending e2e):** `src/guide/` — `tours.ts` (welcome 5 steps, "How to
  handle an alert" 4, "Set up the system" 4 across Users → NFC tags → Hospitals → Settings; viewer
  gets welcome + alerts without the "Decide" step), `GuideProvider.tsx` (AntD `Tour`; opens a step's
  page, waits for its `data-tour` target, then shows it; welcome starts once per user on this
  device), `HelpMenu.tsx` (sidebar Help: replay tours, "Show tours automatically" switch).
  `data-tour` markers on Overview, Alerts, export, Users, Tags, Hospitals, Settings. Page tests
  run with the switch off (setup); `guide.test.tsx` 4. Admin vitest 62.
- **E7-6 field guidance (done, pending e2e):** driver.js **1.10.2** (MIT, no deps; 1.11.0 skipped
  as 1 day old; audit clean), `pages/common/fieldGuide.ts` (home tour: tap, check camera & GPS,
  tag not working (engineers), account menu; once per user; recorded when closing starts — in
  jsdom the post-animation hook never fired), `FirstTimeTip.tsx` + `tips.tsx` (registration 5 tips,
  verification 3), account menu "Show me around" / "Show tips again". Field vitest 72.

- **E12-17 Help pages + screenshots + PDFs (done):** `pages/help/` in both apps (role-filtered
  guides; admin prints to PDF; field "Step-by-step guides" in the account menu). Generator:
  `playwright.guides.config.ts` + `guides/` (field first: registers a console as "Asha Sharma",
  verifies as "Ravi Kumar", second visit from 2 km raises the alert; then the admin guide as demo
  admin "Priya Mehta"), `shot()` outlines the step's element in amber, `printGuide()` → A4 PDFs.
  `scripts/guides.sh` / `make guides`: recreates `geo_guides`, throwaway admin password, API +
  Vite on 8012/5185/5184, runs, stops everything and always deletes `test-results`. Issues found
  and fixed while building it: first run showed test data (E2E names) → clean demo DB; a separate
  SeaweedFS bucket failed (no free volume slots locally) → shared bucket, random keys; Vite's HMR
  keeps the network busy (no `networkidle`); AntD 6 puts the dialog role on the modal/drawer box;
  a page reload raced the registration draft → camera switched by flag; a wrapped API process
  survived cleanup → `exec` + port sweep. Result: 28 screenshots (1.9 MB) + 7 PDFs (2.6 MB),
  stable on repeated runs; production build copies them (`dist/help`). e2e: admin Help pictures
  load + welcome tour for a first-time user; engineer Help shows engineer guides only. e2e sign-in
  helper turns auto-tours off. Docs: TECHNICAL_GUIDE (guidance + `make guides`), MANUAL_TESTING
  6k, README. Board: E7-6, E12-16, E12-17 → done (repo + live).

### R58: "you document the credentials also in creds.md"
- Created `creds.md` at the repo root (mode 600) with **local/test credentials only**: native dev
  admins, Docker stack admin, e2e and guide demo accounts, local DB roles, Docker stack secrets
  from `infra/.env`, native storage keys, and how to reset a password. Written by a script from the
  scratchpad files and `infra/.env`, so no password went through the chat. Kept out of git
  (`.gitignore`), Docker builds (`.dockerignore`), the formatter (`.prettierignore`) and the local
  gitleaks scan (path allowlist, like `.env`). Verified the native admin passwords sign in (200).
  The guide admin's password is random per `make guides` run and not stored.
- **Mistake to report:** while checking the scratchpad files I printed the four one-line test
  passwords into the session output (local accounts only; nothing in repo files besides creds.md).
- Memory updated: owner wants local creds in git-ignored `creds.md` (never secrets in WORKLOG/docs).


### R59: "can't we use Google Maps API?" (screenshot of the Overview console map)
- Answered with the trade-offs (own OpenStreetMap tiles chosen in E13: no key, no billing, no
  third-party requests, CSP stays `'self'`, staff positions not sent to Google; Google: familiar
  look, satellite, better place names, but key + billing account, CSP opened to Google domains,
  Google's terms require their own map component, data leaves to Google). Offered: (a) keep OSM
  and fix the plain grey clusters (status colours) — small; (b) Google as an optional map provider
  behind a key, admin dashboard only, ~1 day; asked which. No changes made.

### R60: "I want google map as primary and mainly its free account" (owner shared a Google Maps API key)
- Key received in chat; **not written to WORKLOG or any tracked file** (will go to git-ignored
  `apps/admin-web/.env.local` and `creds.md` after "go"). Sent the design (Google primary,
  OSM automatic fallback, CSP for the admin app only, staying in the free tier via quota caps +
  key restrictions, Map ID). Waiting for "go"; no code changed.

### R61: "g" (go: Google Maps primary, OSM fallback, demo Map ID for now)
- New board task **E13-4** (in progress). Key stored only in git-ignored
  `apps/admin-web/.env.local` and `creds.md` (never in tracked files or here).

- **E13-4 progress:** Google libraries `@googlemaps/js-api-loader` 2.1.3 + `@googlemaps/markerclusterer`
  2.6.2 (Apache-2.0) + `@types/google.maps` 3.66.7 (older than the 4-day-old latest); audit clean.
  `components/map/`: `mapShared.ts` (shapes, colours, safe popups, `worstTone`), `mapProvider.ts`
  (key / Map ID from `VITE_*`, `gm_authFailure` → fallback), `GoogleConsoleMap.tsx` (advanced
  markers with `gmp-click`, clusters coloured by worst status, circles, Map/Satellite, cooperative
  gestures, no Google place pop-ups), `LazyMap.tsx` (Google when configured, OpenStreetMap
  otherwise or after any Google failure). Google chunk 10.6 KB gzip (OSM 89 KB).
  Gateway: per-app CSP (`$csp_admin` adds only maps.googleapis.com, maps.gstatic.com, Google Fonts;
  field `$csp_field` unchanged). **Verified in Chromium on a production build with the admin CSP:
  Google map rendered, no "development only" watermark (billing OK), 0 CSP violations without
  `'unsafe-eval'`, only Google's 4 hosts contacted.** Docker: build args + `infra/.env` (key added
  locally); staging workflow reads secret `STAGING_GOOGLE_MAPS_API_KEY` / var `..._MAP_ID`.
  Tests: 4 Google map tests (fake API), e2e map test provider-aware → native e2e **23 passed**.
  `make test`: API/vision/field/client/ui green; **admin vitest flaky under machine overload**
  (load average 11–22 from macOS updates/Chrome; 7 GB swap): 5–14 random timeouts per full run,
  every file passes alone (e.g. settings 4/4 in 22 s). Docs: `docs/maps.md` (Google Cloud setup:
  billing, key restrictions incl. localhost:5185 for `make guides`, quota cap, ₹1 budget, Map ID),
  security checklist, client question #13 (privacy), TECHNICAL_GUIDE, deployment item 14.
- **E13-4 done:** admin vitest now runs one file at a time (`fileParallelism: false`): reliable
  on this 8 GB Mac under load (66/66 in 147 s). `make guides` regenerated with Google Maps (admin
  guide script accepts either map). Final `make test` exit 0: API 377 (98%), vision 58, field 72,
  admin 66, api-client 25, ui 12. Native e2e 23 passed + 3 gateway-only skipped. Board: E13-4 →
  done (repo + live). **Owner to do in Google Cloud:** restrict the key (websites incl.
  localhost:5175/5185/8080, Maps JavaScript API only), daily quota cap, ₹1 budget alert, create a
  Map ID (`docs/maps.md`).


### R62: "don't you think the error is incorrect?" (field sign-in screenshot, localhost:8081)
- Owner typed the creds.md placeholder `e2e.engineer.<run> @example.com`. The field app showed
  "Enter your email and password." although both were filled, with both boxes red: misleading.
  Fixed `apps/field-web/src/pages/LoginPage.tsx`: per-field messages ("Enter your email
  address." / "This isn't a valid email address (for example name@company.com, no spaces)." /
  "Enter your password."), only the faulty box marked (`aria-invalid` + `aria-describedby`),
  message clears when that box is edited; messages placed after the label (not inside it, which
  would change the box's accessible name). Test extended (placeholder case); field vitest 72/72.
  Checked visually on :5174.
- Also: localhost:8081 is the Docker stack (off since Rancher Desktop was quit); field app runs on
  :5174. creds.md fixed: `<run>` was a placeholder for per-test-run accounts → created real dev
  accounts `ravi.kumar@example.com` (engineer) and `asha.sharma@example.com` (sales), both sign in
  (200); creds.md explains the e2e names. (Passwords only in creds.md, not here.)

### R63: "check logs" (screenshot: localhost:8081/login "Cannot reach the server")
- Checked: nothing listening on 8080/8081 (Docker stack off; Rancher Desktop quit); native API log
  showed no request from that tab. Message is correct. Told owner to use :5174 (field) and :5175
  (dashboard); offered to restart Docker on request. No code changes.

### R64: "what's pending in terms of technical development, apart from deploying"
- Answered from docs/progress-board.json. Buildable now without the client: E15-1 (audit per-endpoint
  coverage), E15-2 (mobile + desktop viewport e2e, fallback flow), E15-5 (load test, 50 concurrent
  submissions with images), E16-1 (prod compose + env templates), E16-2 (backup/restore scripts +
  local drill), E16-4 tooling (TG label sheet + bulk load), E16-5 docs (runbook, admin guide,
  1-page field guide), monitoring config part of E16-3. Needs devices/tags/client: E15-3, E15-4,
  E15-6, E4-6, vision tuning (E0-7 photos). Note: admin vitest timed out under heavy machine load in
  earlier runs; latest full `make test` passed. No code changes; board unchanged.

### R65: "check if everything is running or not" (2026-11-17)
- All native services up: Postgres :5432, API :8010 (/healthz + /readyz 200), vision :8100 (200),
  field :5174 and admin :5175 (200, both proxy to the API: login with empty body → 422 as expected),
  SeaweedFS :8333, Mailpit :8025/:1025. Docker stack (:8080/:8081) off by design. Load avg ~2.
  No code changes.

### R66: "nearby list only works if master data exists; first scan must create the master; what if NFC and QR both fail?" (screenshot of /scan nearby list)
- Confirmed gap: registration only starts from the tag link (/t/:token); /scan fallback (label
  scan, nearby list) only finds consoles already registered. No QR by design (R12); each tag has a
  printed TG-code label; the secret token is never printed.
- Proposed design (waiting for "go"): E10-5 "Type the tag code" (TG-code entry → register/verify,
  marked for admin review, rate-limited, unassigned-only for registration) and E10-6 "Register
  without a working tag" (console created as "tag to be fitted", admin alert, tag attached later).
  No code changes yet.

### R67: "go" (build E10-5 type the tag code + E10-6 register without a tag)
- **Built:** API: `POST /tags/lookup` (typed TG code, normalised; gateway zone `tag_lookup`
  10/min/IP), `POST /tags/fit` (field staff fit a tapped new tag to an untagged console),
  `GET /consoles/untagged`, `/assets?tagged=` (+ map, CSV export); registrations take
  `entry_method` NFC / TAG_CODE / MANUAL (no tag, reason required; `tag: null`); visits take
  TAG_CODE (rule `entry_method` warn → always reviewed); flags `tag_code_entry`,
  `registered_without_tag` → TAG_REPLACEMENT alerts; migration 0009 (TAG_CODE in the
  entry_method check). Field: `/code`, `/code/:code/register|verify`, `/register/no-tag`,
  `/t/:token/fit`; sales get "Tag not working?" on Home; engineers get "Type the tag code" on
  /scan. Dashboard: tag filter "Waiting for a tag", "To fit" tag column, console banner + "Fit a
  tag" (assign). Help: new engineer step + sales guide, `make guides` regenerated (new PDF
  `docs/guides/sales-tag-not-working.pdf`).
- **Deviation from the design:** no separate tag-label photo; the console photo hint asks for
  the tag and its code to be visible (admin checks it). Told the owner.
- **Verified:** `make test` exit 0 (API 404 / 98%, vision 58, field 93, admin 69, api-client 25,
  ui 12); native e2e 24 passed + 3 gateway-only skipped (new test: register without tag → fit
  tag → verify by typed code); migration up/down/up + `alembic check` clean on dev DB.
- **Not verified:** nginx config change (needs Docker: `make up` + `make check-gateway`).
- **Note:** a grep of creds.md during this work printed local test passwords into the tool output
  (local dev values only); owner told.
- Board: E10-5, E10-6 added → done (repo file + live board). Files: services/api (tags, registrations,
  visits, consoles, assets, exports, alerts, validation, enums, migration 0009, tests), apps/field-web
  (TagPage, code/, fit/, register, verify, HomePage, ScanPage, help guides, tests), apps/admin-web
  (consoles, tags modals/queries, tests), packages/api-client, infra/nginx, e2e/field.spec.ts,
  guides/field.guides.ts, docs (TECHNICAL_GUIDE, progress, security-checklist, board).

### R68: "do you have my github?"
- Checked: the project folder is not a git repository (no `.git`, no remote); GitHub CLI `gh` is
  installed but not signed in; global git identity is set (user name only noted, no secrets);
  no GitHub repo URL in the docs. No changes.

### R69: screenshot of GitHub "Create a new repository" (owner harshitsaxena-coder, name translumania-geo-tagging, visibility Public)
- Advised: choose **Private** (client code); keep README / .gitignore / license off (repo already
  has its own). Noted git identity on this Mac differs from the GitHub account (set a repo-local
  identity when git is set up). Found `.gitignore` rule `.env.*` also hides
  `infra/.env.staging.example` (should be tracked): fix offered for the git setup step. No changes.

### R70: screenshot: private repo harshitsaxena-coder/translumania-geo-tagging created
- Done: `git init -b main`, remote `origin` = the new repo (HTTPS); `.gitignore` now keeps
  `*.example` env templates (`!.env.*.example`, so `infra/.env.staging.example` is tracked).
  Nothing staged or committed (owner commits).
- Checked the 432 files `git add -A` would include: no creds.md, .env, .env.local, .local-data,
  tools/, node_modules, test-results; secret-pattern grep clean; gitleaks on exactly those files:
  no leaks. Largest file 1.3 MB (e2e camera fixture).
- Open: repo-local git identity (owner's commit email), `gh auth login`, first commit + push by owner.

### R71: "but i wanted two separate services, one for backend and one for frontend"
- Explained the current layout (one repo; backend = services/api + services/vision, frontend =
  apps/admin-web + apps/field-web + packages; they already run and deploy as separate services)
  and the two meanings (separate deployments vs separate GitHub repos); asked which. No changes.

### R72: "lets continue with A only" (one repo, backend and frontend as separate services)
- Sent the design (backend service = API + vision + DB + storage behind its own API gateway;
  frontend service = static admin + field apps behind their own web server that forwards /api to
  the backend, so the browser stays on one address; separate images, compose files and deploy
  workflows triggered by changed paths). Waiting for "go". No changes.

### R73: "first push to github, i have already did the setup, also dont include claude as author"
- Owner explicitly asked me to commit and push this once (overrides the CLAUDE.md "never commit/push"
  rule for this request only). Checked: repo-local identity set, `gh` signed in as
  harshitsaxena-coder; staged 432 files, no creds.md / .env / local data; gitleaks on staged files:
  no leaks. Commit `b53f73f` "Geo Tagging: initial import", author Harshit Saxena, no Claude
  co-author line; pushed to origin/main (private repo). Verified on GitHub: private, creds.md absent.
  GitHub Actions CI started on the push.

### R74: "go" (option A: separate backend and frontend services, one repo; E1-14)
- **Built:** backend stack `infra/backend.compose.yml` (project geo-backend: postgres, migrate, api,
  seaweedfs, vision, mailpit, new **api-gateway** `infra/nginx/Dockerfile.api` + `api-gateway.conf`,
  127.0.0.1:8090, network `geo-edge`); frontend stack `infra/frontend.compose.yml` (project
  geo-frontend: **web** = both apps, forwards /api + /geo-images to `BACKEND_SCHEME/HOST/PORT`, rendered
  from `nginx/templates/backend.conf.template`). Shared `snippets/http-common.conf`; rate limits at
  both gateways; API gateway trusts X-Forwarded-For only from `nginx/trusted-proxies/` (private
  networks by default). Overrides `backend|frontend.tls.yml`, `.images.yml`; old
  `docker-compose*.yml` removed (git rm, staged). Volumes keep names geo-tagging_pgdata/_s3data.
  Makefile `up` (backend --wait, then frontend), `backend-up`, `frontend-up`, `down`, `logs`;
  `check-gateway.sh` checks both images (5 modes); security scan + CI build 4 images;
  `deploy-staging.yml` = jobs changes → backend → frontend (per changed paths since the last
  successful deploy, or chosen by hand; backend first); provision adds /etc/geo/tls/api.
- **Also:** GitHub CI on the first push failed 1 API test (`test_production_rejects_insecure_defaults`
  read the machine's GEO_DATABASE_URL): fixed by passing the dev URL explicitly.
- **Verified (Docker, Rancher started then quit; old single stack stopped first, data kept):**
  apps 200, API 401 via both apps, gateway /healthz 200; headers not duplicated; request ID end to
  end; API audit IP = visitor (172.24.0.1), not the web container; e2e 27/27 (incl. 3 gateway-only);
  check-gateway OK; Trivy clean after an uncached rebuild (libxslt fix); API 404 passed; prettier OK.
- **Not verified:** a real separate-server deploy (no servers yet).
- Board: E1-14 added → done; E1-13 note updated (still blocked). Nothing committed or pushed.

### R75: screenshot + log of the failing GitHub check (API tests, 1 failed / 403 passed)
- Same run as the first push (b53f73f, run 44032241587): the old version of
  `test_production_rejects_insecure_defaults`. Already fixed locally in R74 (passes with any
  GEO_DATABASE_URL), not yet pushed. Deploy run was skipped (no STAGING_HOST). No changes.
