# Progress against TASKS.md

Live board: https://claude.ai/artifact/3qhj2GC4yuJ9jQKZNXR48D · task statuses: `docs/progress-board.json`
(update both on every task change — see CLAUDE.md).

## Sprint 1: foundation, data model, authentication ✅

| Task | Status | Notes |
|---|---|---|
| E1-1 Monorepo skeleton, Makefile, README | ✅ | pnpm workspace + uv projects |
| E1-2 docker-compose stack | ✅ | postgres, migrate, api, vision, gateway; read-only containers, dropped capabilities. S3 storage deferred to E6 (MinIO no longer publishes images) |
| E1-3 CI | ✅ | lint, types, tests, coverage gate, audits, migration drift, client drift |
| E1-4 Code standards | ✅ | ruff (+format), mypy --strict, eslint strict-type-checked, prettier; pre-commit hooks (`.pre-commit-config.yaml`, added after audit) |
| E1-5..7 API foundation | ✅ | settings with prod safety checks, JSON logs + request IDs, uniform errors, health/readiness, pagination |
| E1-8 Vision skeleton | ✅ | internal token auth (constant-time), health |
| E1-9..12 Frontend shells | ✅ | tokens, admin (AntD) + field (lightweight) apps, generated typed client; offline + error screens in both apps (E1-11, added after audit) |
| E1-13 Staging environment | ⏳ | needs a target host; compose stack is ready |
| E2-1..5 Data model | ✅ | all Phase 1 tables, constraints, indexes, append-only audit trigger, default settings; `make seed-demo` (E2-5, added after audit) |
| E3-1..7 Auth & users | ✅ | Argon2id, JWT + rotating refresh with reuse detection (60 s retry grace), lockout, RBAC, users CRUD UI, "keep me signed in" (E3-6, added after audit) |

### Verification
- API: 74 tests on real PostgreSQL, 97% coverage; vision: 6 tests, 99%.
- Web: 51 unit/component tests; 7 Playwright browser tests (5 functional ones re-run on 2026-11-06
  against local dev servers; the 2 gateway-header tests need the Docker stack).
- Security checks performed: forged/expired/alg-none JWTs rejected; refresh-token reuse revokes the
  family; lockout under concurrent attempts; CSRF origin check; LIKE-wildcard escaping; open-redirect
  guard; DB app role cannot alter/drop tables or disable the audit trigger; gateway rate limit returns
  429; CSP/Permissions-Policy/X-Frame-Options present; no tokens in web storage.
- Measured latency (local): `/auth/me` ~4 ms, user list ~6 ms; login ~90 ms (Argon2 by design).

### Sprint 1 audit (2026-11-06)
Code review against the board plus black-box probes of the running API (18 checks, now 18/18) and
the e2e suite. Found and fixed:

| # | Finding | Fix |
|---|---|---|
| 1 | Field staff signed out (whole session family revoked as "theft") when a refresh response was lost on a weak network or two tabs refreshed at once | 60 s grace window: a rotated token whose replacement was never used is retried (`auth.refresh_retry`); migration 0002 adds `refresh_tokens.replaced_by_id` |
| 2 | Unexpected 500s had `request_id: null`, no X-Request-ID/security/CORS headers, were logged twice and dropped keep-alive connections | `UnhandledErrorMiddleware` (innermost) renders the uniform 500 inside the other middleware |
| 3 | `PATCH /users/{id}` with `null` for role/full_name/is_active returned 500 | 422 `validation_error` per field; mobile/region can still be cleared |
| 4 | "Password must not contain the email name" only applied on create | Also on admin reset and self-service change |
| 5 | Locked accounts returned 429 `account_locked`, revealing which emails exist | Same 401 `invalid_credentials` + message for every failure; message mentions the lockout |
| 6 | Field app showed the login page when the server was unreachable at start | New `offline` session state + "No connection" screen with auto-retry (session kept) |
| 7 | No route error boundary (failed page downloads showed React Router's developer page) | Error boundary in both apps ("Update available" / "No connection" / "Something went wrong") |
| – | Board said done but missing: pre-commit hooks (E1-4), offline/error screens (E1-11), demo data (E2-5), "remember me" (E3-6) | All four implemented and tested |
| – | `make lint` was a no-op; `make help` hid `make e2e`; setup commands undocumented | Fixed; README + guide list every command, incl. running without Docker |

Still open: `docs/PRODUCTION_PLAN.md` and `docs/TASKS.md` are referenced but missing from the repository
(owner to add).

## Sprint 2: NFC tags (E4) ✅ (E4-6 blocked on real tags)

| Task | Status | Notes |
|---|---|---|
| E4-1 Token generator, batches, CSV | ✅ | `POST /api/v1/tags/batches` (admin, 1–500) and `create-tags` CLI (private CSV, never overwrites); 128-bit tokens stored as SHA-256 only; TG codes from a sequence (no duplicates under concurrency); `test_tags` flag outside production; tests prove tokens never reach logs (incl. SQL), audit or the DB |
| E4-2 Resolve | ✅ | `POST /api/v1/tags/resolve` (token in body; outcome per role/tag/console status; minimal console fields; every call audited); gateway masks `/t/<token>` as `/t/***` and limits resolve to 30/min/IP (verified with the real nginx config: 0 token occurrences in gateway/API logs; 429 after the burst) |
| E4-3 Lifecycle | ✅ | `GET /tags`, `GET /tags/{id}` (admin, viewer); `assign`, `revoke` (reason required, final), `replace` (atomic, both rows locked in fixed order) for admins; one active tag per console proven under concurrent requests; every change audited |
| E4-4 Field landing | ✅ | `/t/:token` resolves once per tap (POST body) and shows one screen per outcome, incl. unknown, offline (retry) and rate-limited; console card for engineers; register/verify hand off to placeholder screens until E8/E9. 21 unit tests; e2e: sign-in resume, sales → registration, revoked, unknown, offline |
| E4-5 Admin tags page | ✅ | Sidebar "NFC tags" (admin + viewer read-only): search code/serial, status filter, console + hospital, revoke reason. **Create tags**: CSV stays on screen, Download CSV, Print labels (TG codes only, TEST marked; no URLs/QR), cannot close until "I have saved the file" is ticked; browser-leave and in-app navigation warnings. Revoke (reason required) and Replace (pick unassigned tag) dialogs. 10 component tests + e2e |
| E4-6 Tag writing + device test | ⛔ blocked | Guide and checklist ready: `docs/nfc-tag-writing.md` (client-owned tag domain, NTAG213 / on-metal check, mandatory permanent lock, CSV handling). Needs the owner with 10 real **test** tags on Android + iPhone, and the confirmed tag domain before any production tag |

## Sprint 2: images, field capture, vision (E6 → E7 → E5) ✅

| Task | Status | Notes |
|---|---|---|
| E6-1 S3 adapter, pre-signed URLs | ✅ | `POST /api/v1/uploads` (sales/engineer): type/size checked, server-chosen key, pre-signed PUT signing Content-Type + Content-Length, signed ticket. SeaweedFS 4.50 (`make storage-up`, compose service, CI step), telemetry off. Same-origin `/geo-images/` path via gateway and Vite. Verified on real SeaweedFS: wrong size/type/key → 403, unsigned read → 403; through the real nginx config: upload OK, DELETE/POST refused, 0 signatures in logs |
| E5-4 Image quality | ✅ | Vision `POST /v1/quality`: blur, brightness, pHash, SHA-256, EXIF time; safe decoding. On the 4 real label photos: blur 242–296 vs threshold 60; different consoles ≥16 pHash bits apart (threshold 6). 26 vision tests |
| E6-2 Upload completion | ✅ | `POST /api/v1/uploads/complete`: ticket/owner check, object size/type check, vision quality, thresholds from `app_settings`, pending image row (migration 0004), audit, idempotent, retry-safe on vision outage. Live: real photo ✓, same photo → duplicate, blurred → flagged |
| E6-3 Duplicate detection | ✅ | Exact SHA-256 + perceptual-hash distance (SQL `bit_count`) across all images |
| E7-1 GPS hook | ✅ | Best reading until ≤ 25 m or 20 s; plain-language denied / unavailable / needs-HTTPS states, retry |
| E7-2 Camera | ✅ | Live rear camera only (no gallery), 1600 px JPEG, on-device blur warning on the server's scale, retake |
| E7-3 Live barcode | ✅ | zxing-wasm (self-hosted .wasm, lazy), 2 scales per frame. In real Chromium with the real label 53941 as the camera feed: serial read; also through the gateway under the production CSP |
| E7-4 Upload + drafts | ✅ | `uploadPhoto` (progress, retries, fresh slot on expiry, retry on vision outage); IndexedDB drafts; "Check camera & GPS" screen; e2e uploads through storage + real vision |
| E5-1 Barcode decode | ✅ | `POST /v1/decode`, zxing-cpp with multi-scale + SN-crop retry; 4/4 real labels |
| E5-2 OCR + extraction | ✅ | RapidOCR (PP-OCRv6, ONNX, bundled models, no downloads); REF / serial / date extraction anchored to the label layout; REF normalised to the allowed models |
| E5-3 Serial consistency | ✅ | `POST /v1/label`: barcode value, OCR cross-check (`match`), OCR fallback, confidences |
| E5-5 Real-label fixtures | ✅ | 4 real labels: 12/12 fields; 16 degraded variants: 48/48 correct; a wrong value fails the build. Extend with the E0-7 photo set |
| E5-6 Models in the image | ✅ | Bundled models + build-time warm-up; ONNX Runtime telemetry off; threads/concurrency settings; compose 1.5 GB / 2 CPUs; verified in the container with no network, read-only, no capabilities |

### Sprint 2 verification (2026-11-06, production-like local setup)
- Database roles created by the real `01-roles.sh` (DB renamed): migrations as `geo_owner`, API as
  `geo_app`. `geo_app` can use the tag-code sequence and insert audit rows; cannot update/delete audit
  rows, drop/alter tables, disable the trigger, create tables or reset the sequence.
- Real nginx config in the stock gateway image (read-only, no capabilities) serving the production
  builds and proxying to the `geo_app` API: **all 12 e2e tests pass**, incl. security headers,
  Permissions-Policy, browser-leave warning and print layout of the label sheet (TG codes only).
- Log hygiene: 9 tag page loads logged as `/t/***`, 0 unmasked; 0 tokens in API logs or audit rows.
- Live lifecycle (console inserted by SQL until E8): assign; second assign → 409
  `asset_has_active_tag`; engineer tap → console card → verification; sales tap → already registered;
  replace in the dashboard → old tag "no longer in use", new tag opens the same console; DB shows one
  active tag and the replacement link; audit has `tag.assigned`, `tag.replaced` ×2.
- Not run: the 2 remote pre-commit hooks (blocked by the session's permission policy; run
  `uvx pre-commit run --all-files` in a git clone), Docker image builds (VM memory), real phones/tags (E4-6).

## Sprint 3: sales registration (E8) ✅

| Task | Status | Notes |
|---|---|---|
| E8-5 Hospitals | ✅ | Search (nearest first by GPS), field staff add missing hospitals for review, admin approve; migration 0005 |
| E8-2 Prefill | ✅ | Label photo → vision `/v1/label` (allowed REFs from settings) → suggestions with source/confidence, stored on the image |
| E8-1 Register | ✅ | One transaction: asset (PENDING_VERIFICATION, GPS baseline) + tag ACTIVE + registration visit + photos + audit; idempotent per submission; review flags |
| E8-4 OCR vs corrections | ✅ | OCR raw / extracted / user-corrected stored separately; corrections computed server-side and audited |
| E8-3 Field screens | ✅ | 6-step registration with source chips, hospital picker, drafts on the phone, GPS required; e2e on the real stack (fake camera with a real label → OCR → registered → engineer sees *Verify console*) |

Also: `cleanup-uploads` command for abandoned photos (run hourly). Totals: API 195 (98%), vision 58
(98%), web 104; e2e 14/14 on the rebuilt Docker stack.

### Full Docker stack verified (2026-11-06, Rancher VM 6 GB / 7 CPUs)
- `make up` builds and starts all services in ~90 s: postgres, seaweedfs, migrate (schema 0004 +
  bucket), vision (OCR warm-up 450 ms), api, gateway; all healthy.
- `make e2e`: **13/13** against the real stack, incl. gateway security headers, Permissions-Policy and
  the device check (fake camera with a real label → live barcode read → upload through gateway →
  SeaweedFS → API → vision container).
- Vision container with production limits (1.5 GB, 2 CPUs), no network, read-only FS, no
  capabilities: all 4 real labels read correctly in ~1 s each.
- Stack logs (533 lines): 0 unmasked tag paths, 0 upload signatures, 0 tokens.

## Sprint 3: engineer verification (E9) + validation engine core (E11-1/3/5/6) ✅

| Task | Status | Notes |
|---|---|---|
| E11-1 Rule framework | ✅ | Pure rules return pass / warn / fail + message + details; stored on the visit; thresholds from settings |
| E11-3 Location rules | ✅ | Accuracy-aware geo-fence: definitely outside → Exception, uncertain → Needs review; accuracy > 50 m → Needs review |
| E11-5 Photo rules | ✅ | Blurry/dark → review; reused photo → Exception; photo older than 30 min → review |
| E11-6 Status machine | ✅ | Worst rule decides; asset status follows; floor/room changes wait for an admin |
| E9-1 `POST /visits` | ✅ | Engineer only; fresh visit photo + GPS + details; idempotent and race-safe; audit + structured log |
| E9-2 Verification screens | ✅ | Photo → details pre-filled from the record ("was:" markers, condition each visit, observations) → review with GPS; draft on the phone, same submission ID on retry |
| E9-3 Result screen | ✅ | Verified / Needs review / Exception with the reasons in plain words and the distance |

Verification (2026-11-07): `make test` green (API 234 tests 97.7%, vision 58 98.5%, field-web 56,
admin-web 25, api-client 22, ui 12); `make build` green; Docker stack rebuilt, `make e2e` **15/15**
incl. the new run: engineer verifies the console registered by the sales test → **Verified**, then
from 2 km away → **Exception** with "You are 2.0 km from where this console was registered (allowed
100 m)." Stack logs: 0 unmasked tag paths, 0 upload signatures, 0 server errors.
Found and fixed by the tests: concurrent retries of one submission returned 409 (duplicate check
now repeats under the tag lock); the response included internal rule details (now message only).


## Visual design pass (E7-5 field app, E12-14 admin) ✅

Owner rejected the first field-app look as POC-grade and approved a design canvas (R27). Delivered:
field app restyled end to end (split sign-in, branded header with step progress, home with account
menu, result banners for Verified / Needs review / Exception and "Console registered", GPS status
with icons, offline/error screens, framed column on desktop); admin restyled to match (split sign-in,
navy sidebar, Overview tiles with live tag and field-staff counts replacing the wrong "no assets"
message, equal table rows, icon action buttons). Fonts self-hosted.

Verification (2026-11-07): `make test` green (API 234, vision 58, field 57, admin 27, api-client 22,
ui 12); `make build` green; Docker stack rebuilt; `make e2e` **15/15** (the verification e2e passed 3
runs in a row after its synthetic camera scene was made reliably sharp); stack logs clean. Found and
fixed on the way: the production build inlined a small font file as a `data:` URI, which the CSP
blocks (caught by the admin e2e console check) — builds now never inline fonts.

**Next:** E10 "Can't tap NFC?" fallback (`/scan`), design first.

## Sprint 3: "Tag not working?" fallback (E10) ✅

| Task | Status | Notes |
|---|---|---|
| E10-1 Lookup by serial | ✅ | `GET /consoles/by-serial/{sn}` + `POST /consoles/identify` (the server reads the label photo); engineer/admin, minimal fields, audited, gateway 30/min |
| E10-2 Nearby | ✅ | ≤ 20 consoles within 2 km, nearest first, region-scoped, audited |
| E10-3 Visit fields + scoring | ✅ | Label scan confirmed → needs review (tag needs replacing); other console's label → exception; nearby pick → needs review; ≥ 2 nearby picks in 7 days per engineer or console → exception; migration 0006 |
| E10-4 `/scan` screens | ✅ | Tips → scan label → confirm → same verification steps; nearby list with required reason; links from Home and tag error screens |

Verification (2026-11-07): `make test` green (API 266, 97.9%; vision 58; field 66; admin 27;
api-client 22; ui 12); `make build` green; Docker stack rebuilt (migration 0006 applied); `make e2e`
**17/17**, incl. the fallback on the real stack (label read by the vision service on the server,
console chosen nearby → Needs review) and the gateway rate limit on console lookups. Found and fixed:
the phone's live barcode reading could be stale when it arrived just before the shutter (scan and
registration now keep it in a ref).



## Sprint 3: alerts, admin alerts inbox, notifications (E11 + E12-9) ✅

| Task | Status | Notes |
|---|---|---|
| E11-7 Alert generation | ✅ | Every warning/failure raises an alert in the visit's transaction; one open alert per console per type (repeats grouped, severity escalates); MULTIPLE_ANOMALIES rollup (3 exceptions in 7 days per console / engineer); registration flags → alerts |
| E11-8 Alert actions API | ✅ | List/filter/search, summary, detail with evidence and photos, acknowledge, assign, resolve (accept change / approve relocation), dismiss; note required; console → Verified when its last alert closes; audited; viewers read-only |
| E11-10 Overdue job | ✅ | `flag-overdue` daily (60 days); the next visit closes the alert |
| E11-2 / E11-4 / E11-9 Rules | ✅ | Refusals (mandatory fields, tag/console, role) covered by API tests; data mismatches via label serial + floor/room + registration flags; every rule unit-tested incl. edge cases |
| E11-11 Notifications | ✅ | Email (SMTP; Mailpit locally) and SMS (open-source SMS Gateway for Android) via a transactional outbox with retries; per-severity settings; runbook `docs/notifications.md` |
| E12-9 Alerts inbox | ✅ | Sidebar Alerts with count, filters, detail panel with record-vs-visit, checks, photos side by side, actions; Overview tile |

Verification (2026-11-07): `make test` green (API 297, 97.8%; vision 58; field 66; admin 33;
api-client 22; ui 12); `make build` green; Docker stack rebuilt (migration 0007, Mailpit);
`make e2e` **19/19**, incl. the new admin alerts run (alert email received in Mailpit; location
alert reviewed with evidence and relocation approved). 12 alert emails delivered, 0 recipients in
logs, stack logs clean.



## Sprint 4: admin dashboard data, Pass A (E12) ✅

| Task | Status | Notes |
|---|---|---|
| E12-1 Overview stats API | ✅ | Status mix, verified recently %, overdue, visits 7/30 d, outcomes, share without tag, registrations, recent visits (SQL aggregates) |
| E12-2 Consoles API | ✅ | List (search, filters, sort, open alerts, overdue, tag), detail, history with photos, audit trail, admin edit and retire (audited) |
| E12-3 Visits API | ✅ | Visits list with filters + per-engineer activity |
| E12-5 Overview UI | ✅ | Real KPIs, status bar, needs attention, recent visits |
| E12-7 Consoles UI | ✅ | Filters/sort/page in the URL (shareable) |
| E12-8 Console detail UI | ✅ | Cards, History, Audit trail, Edit details, Retire; map with E13 |
| E12-10 Visits UI | ✅ | All visits + Engineers tab |

Verification (2026-11-09): `make test` green (API 309, 98%; vision 58; field 66; admin 42;
api-client 22; ui 12); `make build` green; Docker stack rebuilt; `make e2e` **20/20** (new: admin
browses consoles newest first, sees the registration with photos, edits the exact location and finds
it in the audit trail, opens Visits and Engineers). Found and fixed: edit/retire returned 500
(async lazy load of `updated_at`); sidebar didn't highlight Consoles/Visits.

**Open item:** intermittently, a sign-in retried right after a 429 (gateway sign-in limit) did not
go through in automated runs; not reproduced reliably, and a person sees an enabled button. The e2e
now signs in once per admin file. Investigate during E14 hardening.



## Sprint 4: maps (E13 + E12-6) ✅

| Task | Status | Notes |
|---|---|---|
| E13-1 Tiles | ✅ | `make tools` (pmtiles CLI, checksum-verified) + `make tiles` (Maharashtra z14 285 MB locally; all India z15 ≈ 5.3 GB for production); gateway `/tiles/` with byte ranges + cache |
| E13-2 Address lookup | ✅ | Nominatim from the server only, ≥ 1 s apart, cached (incl. misses), configurable; `POST /hospitals/geocode` |
| E13-3 / E12-6 Map component | ✅ | Leaflet + protomaps-leaflet, status colours, clustering, allowed-distance circles, safe popups, OSM credit; lazy-loaded (admin only, owner's choice) |
| Maps in the dashboard | ✅ | Overview, Consoles map view, Console detail, Alert panel |

Verification (2026-11-09): `make test` green (API 320, 98%; vision 58; field 66; admin 47;
api-client 22; ui 12); `make build` green (map code is a separate ~89 KB gzip chunk); Docker stack
rebuilt; `make e2e` **21/21** (new: tiles load from our own server as byte ranges, tiles render,
credit shown, no third-party requests, consoles map view, console detail map). Fixed on the way: the
map credit was shown twice.

## Sprint 4: admin dashboard Pass B (E12-4, E12-11, E12-12, E12-13) ✅

| Task | Status | Notes |
|---|---|---|
| E12-4 CSV exports | ✅ | Consoles, Visits, Alerts with the list's filters; Excel-safe (BOM, no formula injection), IST times, streamed, capped at 100,000 rows, audited |
| E12-11 Settings | ✅ | `/settings`: location, photos, visits/repeated problems, console models, alert emails/SMS; validated ranges, audited, applies to the next visit. "Extra fields" split out to E12-15 (ask the client) |
| E12-12 Hospitals | ✅ | `/hospitals` list/map, approve, edit; CSV import: check → find positions (address lookup) → review on map → import (never deletes) |
| E12-13 Polish | ✅ | Download buttons; every page has loading, empty (Clear filters) and error (Try again) views |

Verification (2026-11-09): `make test` green (API 354, 98%; vision 58; field 66; admin 57;
api-client 22; ui 12); `make build` green; stack rebuilt; `make e2e` **24/24** (new: CSV download,
Settings change, hospital import). Found and fixed on the way: registrations ignored the weak-GPS
setting; the import's log line crashed after saving (caught by e2e; regression test added).

## Sprint 5: security hardening (E14) — 5 of 6 done

| Task | Status | Notes |
|---|---|---|
| E14-1 Gateway | ✅ | HTTP and TLS site configs (TLS 1.2/1.3, HSTS, redirect), optional admin IP allowlist, JSON 429s, no duplicated headers; checked with test certificates |
| E14-2 Input limits | ✅ | Guard tests: every endpoint needs sign-in (except 5 public), every input is size-limited; 2 MB body cap; hospital import size bug fixed |
| E14-3 Secrets | ✅ | Production refuses development secrets/passwords and http addresses; no secrets in images; rotation guide |
| E14-4 Scanning | ✅ | Trivy + gitleaks (pinned, checksum-verified) locally and in CI; gateway image: 65 serious issues → 0 |
| E14-5 ASVS L1 review | ⏳ | `docs/security-checklist.md` done; password policy aligned with ASVS 5.0; open: admin sign-in can stay "loading" after a rate-limit answer on the Docker stack |
| E14-6 Personal data | ✅ | Retention clean-up (Settings → Data retention); viewers never see staff emails/phones |

Verification (2026-11-09): `make test` green (API 367, 98%; vision 58; field 66; admin 57;
api-client 25; ui 12); `make security-scan` and `make check-gateway` OK; e2e on the native setup
**21 passed, 3 skipped** (gateway-only checks); on the Docker stack the same suite passed fully in
2 of 6 runs, the failures all being the open sign-in item.

Development now runs natively (no Docker) to save ~6 GB on the 8 GB Mac: `make local-up` +
API/vision/Vite (README "Run natively"); Docker (Rancher Desktop) only for production-like checks.

## Before QA: everything buildable is done (2026-11-09)

| Task | Status | Notes |
|---|---|---|
| E14-5 ASVS review | ✅ | Sign-in after a rate-limit answer fixed and verified (Docker e2e 24/24 three times) |
| E12-15 Extra questions | ✅ | Settings editor, field forms (offline too), server checks, answers on the console page and in CSVs |
| E1-13 Staging | ⏸ blocked | Auto-deploy workflow, provisioning script and runbook ready (`docs/staging.md`); needs a server |
| E0-1…E0-7 | ⏸ blocked | Client documents ready in `docs/client/`; waiting for the client's answers, tags, list, photos |
| E4-6 Real tags | ⏸ blocked | Needs 10 sample tags, both phones and the final tag domain |

Verification: `make test` green (API 377, 98%; vision 58; field 69; admin 58; api-client 25; ui 12);
native e2e 21 passed + 3 gateway-only skipped; security scan clean.

**Next:** send `docs/client/` to Translumania. As answers arrive: staging server, real-tag test,
hospital import. Then E15 (QA) and E16 (go-live).

## Sprint 6: user guidance ✅

| Task | Status | Notes |
|---|---|---|
| E12-16 Dashboard tours | ✅ | Welcome tour (first sign-in), "How to handle an alert", "Set up the system"; Help menu to replay |
| E7-6 Field guidance | ✅ | Home tour for engineers and sales; first-time tips on each registration/verification step |
| E12-17 Help + PDFs | ✅ | `/help` in both apps with real screenshots; 7 printable PDF guides in `docs/guides/`; `make guides` regenerates them from clean demo data |

Verification (2026-11-09): `make test` green (API 377, 98%; field 72; admin 62; api-client 25;
ui 12; vision 58); native e2e 23 passed + 3 gateway-only skipped; `make build` green.

## Sprint 7: tag-less fallbacks (E10-5, E10-6) ✅

Why: the nearby list only finds consoles that are already registered, so on a first visit with a
tag the phone can't read (and no QR, by decision), registration was impossible.

| Task | Status | Notes |
|---|---|---|
| E10-5 Type the tag code | ✅ | `/code` in the field app; `POST /tags/lookup` (10/min per IP at the gateway); registration and verification by `TAG_CODE`, always reviewed (TAG_REPLACEMENT alert); migration 0009 |
| E10-6 Register without a tag | ✅ | `/register/no-tag` (sales, reason required); dashboard filter *Waiting for a tag* + **Fit a tag**; field `/t/:token/fit` (`GET /consoles/untagged`, `POST /tags/fit`) |

Verification (2026-11-17): `make test` green (API 404, 98%; field 93; admin 69; api-client 25;
ui 12; vision 58); native e2e 24 passed + 3 gateway-only skipped (new: register without a tag →
fit a tag → verify by typed code); `make guides` regenerated (new sales guide PDF). Not run: the
nginx config change (new `tag_lookup` zone) needs the Docker stack (`make up`, `make check-gateway`).

### E1-14 Separate backend and frontend services ✅

One repository, two services built and deployed separately: **backend** (API, migrations, vision,
Postgres, SeaweedFS, new API gateway; `infra/backend.compose.yml`) and **frontend** (web server
with both apps; `infra/frontend.compose.yml`). The web server forwards `/api` and photo links to
the API gateway, so browsers stay on one address. Both gateways apply the rate limits. Deploy jobs
run per changed part, backend first; same server or separate servers.

Verification (2026-11-17, Docker via Rancher Desktop, then quit): `make up` builds 4 images and
starts both stacks; e2e 27/27 incl. gateway-only tests; `make check-gateway` 5 modes OK (web HTTP,
web with HTTPS backend, web TLS, API gateway HTTP, API gateway TLS); Trivy: no fixable HIGH /
CRITICAL in the 4 images (a libxslt fix needed an uncached rebuild); API records the visitor's IP
through both hops. Not run: a real two-server deploy (needs the staging servers).

Also fixed: one API test depended on the machine's database URL and failed on GitHub's CI (first
push); it now passes everywhere.

**Next:** owner/client items (E0, E1-13, E4-6), then E15/E16.
