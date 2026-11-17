# Security checklist: OWASP ASVS 5.0, Level 1 (E14-5)

Self-review of Geo Tagging against the Level 1 requirements of the
[OWASP Application Security Verification Standard 5.0](https://owasp.org/www-project-application-security-verification-standard/).
Each area lists what we do, where it is, and how it is verified. Re-run this review before go-live
(E16) and after any large change.

Status: **Pass** · **Fixed in E14** (found during this review and corrected) · **N/A** (feature not
used) · **Open** (decision or action outside the code).

Last reviewed: 2026-11-09 (Claude Code, R47).

## Summary

| Area | Status | Notes |
|---|---|---|
| V1 Encoding and sanitisation | Pass | ORM-only SQL, React escaping, CSV formula escaping, text-only map popups |
| V2 Validation and business logic | Pass / Fixed | Strict schemas; size limits on every input (guard test); server-side rules |
| V3 Web frontend security | Pass / Fixed | CSP, frame denial, nosniff, strict cookies; duplicated headers fixed |
| V4 API and web service | Pass / Fixed | CORS allowlist, JSON-only bodies, 2 MB body cap, JSON 429s |
| V5 File handling | Pass | Type allowlist, exact size, pre-signed uploads, server-side image checks |
| V6 Authentication | Fixed | Common-password check added; composition rules removed (6.2.4, 6.2.5) |
| V7 Session management | Pass / Fixed | Rotating refresh tokens with theft detection; sign-in timeout |
| V8 Authorization | Pass | Role checks on the server; every endpoint verified by a guard test |
| V9 Self-contained tokens | Pass | HS256 pinned, required claims, 15-minute access tokens |
| V10 OAuth / OIDC | N/A | Not used |
| V11 Cryptography | Pass | Argon2id; token hashes; 32+ character secrets enforced |
| V12 Secure communication | Fixed | TLS 1.2/1.3 gateway config with HSTS (E14-1) |
| V13 Configuration | Pass / Fixed | Start-up secret checks extended; scanners in CI; base image updated |
| V14 Data protection | Fixed | Retention clean-up; viewers never receive contact details |
| V15 Secure coding and architecture | Pass | Dependency audits + image scanning in CI; pinned tools |
| V16 Security logging and error handling | Pass | Structured logs without secrets; audit trail; generic error bodies |
| V17 WebRTC | N/A | Not used |

## Details

### V1 Encoding and sanitisation
- SQL only through SQLAlchemy expressions (bound parameters); `LIKE` searches escape `% _ \`
  (`_escape_like`, `assets/service.py`, `alerts/service.py`). Pass.
- The UI is React: text is escaped by default; no `dangerouslySetInnerHTML`. Map popups are built
  from text nodes (`ConsoleMap.tsx`, test "names can't inject HTML"). Pass.
- CSV exports prefix cells starting with `= + - @` tab/CR with `'` (`exports/csvfile.py`, tests).
  Pass.
- Emails are plain text (`notifications/service.py`). Pass.

### V2 Validation and business logic
- Request bodies are Pydantic models with `extra="forbid"` and trimmed strings (`core/schemas.py`).
- **Every client-supplied string and list has a maximum size**: verified for all endpoints by
  `tests/test_security_guards.py`. **Fixed in E14:** `sort` on two lists and the items of the
  allowed-models list had no limit.
- Business rules (geofence, photo freshness, duplicates, manual entry limits) run on the server
  (`validation/rules.py`); the apps' checks are only for convenience. Pass.
- Rate limits: sign-in 10/min, tag taps / tag fitting and console lookups 30/min, typed tag codes
  10/min (E10-5: codes are sequential, so typed-code visits and registrations are also always
  reviewed), API 20 req/s per IP at the gateway; account lockout after 5 failures
  (`auth/service.py`). Pass (the typed-code limit is not yet checked on the Docker gateway).

### V3 Web frontend security
- Strict CSP (`default-src 'self'`, no inline script, `frame-ancestors 'none'`, `object-src 'none'`),
  `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`,
  `Cross-Origin-Opener-Policy`, per-app `Permissions-Policy` (`infra/nginx`). Checked on pages,
  hashed files, API responses and errors by the e2e test "security headers are on every kind of
  response". **Fixed in E14:** API responses carried some headers twice.
- Refresh cookie: `HttpOnly`, `Secure` (enforced outside local), `SameSite=Strict`, path limited to
  the auth endpoints; cookie endpoints also check `Origin` (CSRF) (`auth/router.py`). Pass.
- Access token in memory only (never localStorage/sessionStorage); e2e checks storage. Pass.
- Field app: everything same-origin. Dashboard: same-origin except **Google Maps** (E13-4, owner's
  choice): the dashboard CSP allows only `maps.googleapis.com`, `maps.gstatic.com` and Google Fonts
  (`$csp_admin`), verified in a real browser with no violations and **without `'unsafe-eval'`**;
  without a key the dashboard uses our own OpenStreetMap tiles. Pass.

### V4 API and web service
- CORS: explicit origins; production refuses `*` and non-https origins (`core/config.py`). Pass/Fixed.
- Request bodies capped at 2 MB in the API itself (`BodyLimitMiddleware`) and 1 MB at the gateway
  (2 MB for the hospital import). **Fixed in E14** (no API-side cap; a full-size import would have
  been refused by the gateway).
- Rate-limited calls return the API's JSON error with `Retry-After` (**fixed in E14**: was an HTML
  page). Errors use one JSON shape with a stable `code` and `request_id`. Pass.
- HTTP methods restricted where it matters (`limit_except` on storage and tiles). Pass.

### V5 File handling
- Uploads: JPEG/PNG/WebP only, exact declared size, ≤ 8 MB, through short-lived pre-signed URLs to
  object storage (never through the API) with signed upload tickets (`uploads/`). Pass.
- Images are re-checked on the server (decode, blur, brightness, duplicates) before use (vision
  service). Pass.
- Photos are served only through short-lived same-origin links with `nosniff`. Pass.

### V6 Authentication
- Passwords: 10–128 characters (bounded for Argon2), no email name inside. **Fixed in E14:** checked
  against common passwords (SecLists top 10,000; `core/common_passwords.sha256`) and words about the
  company/product; **"must contain letters and numbers" removed** (ASVS 5.0 6.2.5: no composition
  rules; passphrases allowed). Tests in `test_users.py`.
- Generic sign-in errors (no account enumeration); lockout + gateway rate limit. Pass.
- Password change and admin reset revoke all sessions. Pass.
- No default accounts: the first admin is created with `create-admin` from an environment variable;
  demo seeding is refused in production. Pass.

### V7 Session management
- Access tokens 15 minutes; refresh tokens rotate on every use, with reuse (theft) detection that
  revokes the family and a 60 s grace for lost responses (`auth/service.py`). Pass.
- "Keep me signed in" off: browser-session cookie and 12 h server limit. Pass.
- Logout revokes the refresh token; deactivation and password changes take effect on the next
  request (`pwv` claim + per-request user check). Pass.
- **Fixed in E14:** the sign-in after a rate-limit answer could stay "loading" (seen in e2e under
  heavy memory pressure). The gateway's 429 is now JSON with `Retry-After`, and the apps' sign-in
  stops after 20 s covering the whole response (body included) with a clear message. Verified: 3
  consecutive full e2e runs on the Docker stack with 29 rate-limited sign-ins, all recovered.

### V8 Authorization
- Roles checked on the server for every endpoint (`require_roles`); **all endpoints are called
  without a token by `tests/test_security_guards.py`** and must answer 401 (only health, sign-in,
  refresh and logout are public). Pass.
- Object-level rules: field staff see only active hospitals and their own pending ones; tags resolve
  by secret token only; viewers are read-only (role tests per module). Pass.

### V9 Self-contained tokens
- HS256 pinned (no `none`, no algorithm confusion), issuer and required claims checked, 15-minute
  expiry, secret ≥ 32 random characters enforced in production (`core/security.py`). Pass.

### V11 Cryptography
- Argon2id for passwords; SHA-256 hashes for refresh tokens and tag tokens at rest; tag tokens are
  random 128-bit values (sized for the NTAG213 chip; guessing is also rate-limited and audited)
  (`core/security.py`). Pass.

### V12 Secure communication
- **Fixed in E14:** TLS gateway configuration: TLS 1.2/1.3 only (Mozilla intermediate), HTTP → HTTPS
  redirect, HSTS 2 years, unknown host names refused (`infra/nginx/sites-tls`,
  `infra/frontend.tls.yml`; backend on its own server: `infra/backend.tls.yml`). Verified locally with test certificates; `make check-gateway`
  validates both modes in CI.
- Outbound: SMTP must use STARTTLS/TLS and the SMS gateway https in production (start-up check). Pass.

### V13 Configuration
- Production start-up refuses development secrets, the development database password, the
  development storage key, insecure cookies, `*`/http origins and http public URLs. **Extended in
  E14** (`core/config.py`, tests).
- API docs and OpenAPI are off in staging/production; nginx hides its version. Pass.
- Images: non-root users, read-only gateway, no secrets inside (inspected). **Fixed in E14:** gateway
  base image updated (Trivy found 65 HIGH/CRITICAL fixable issues; now 0).
- Admin IP allowlist available at the gateway (off by default). **Open (client):** turn it on with
  the office/VPN networks. Note: it restricts the dashboard's address; admin accounts can still call
  the API through the field app's address, so strong passwords and lockout remain the main control.

### V14 Data protection
- Personal data minimised in responses: client viewers never receive staff email addresses or
  phone numbers (`tests/test_personal_data.py` walks every viewer-readable endpoint). Pass.
- **Fixed in E14:** retention clean-up (`purge-expired`, daily): sent alert messages after 90 days,
  sessions 30 days after expiry; configurable on the Settings screen. **Open (client):** how long to
  keep visits and photos.
- API responses `Cache-Control: no-store`; tokens never in URLs or logs (tag URLs masked in gateway
  logs). Pass.

### V15 Secure coding and architecture
- Dependencies pinned by lock files; `pip-audit` and `pnpm audit --prod` in CI; **added in E14:**
  Trivy image scanning and gitleaks secret scanning in CI with checksum-pinned binaries
  (`scripts/get-security-tools.sh`). Pass.

### V16 Security logging and error handling
- Structured JSON logs with request ids; no passwords, tokens, tag URLs, request bodies or personal
  data (checked after each e2e run). Pass.
- Security-relevant events (sign-ins, lockouts, role changes, exports, settings, tag resolution,
  retention) are written to the append-only audit trail in the same transaction. Pass.
- Unexpected errors return a generic message with a request id; details only in logs. Pass.

## Open items (for the client / go-live)
1. Turn on the admin IP allowlist with the client's networks (or decide not to).
2. Decide how long visits and photos are kept (DPDP).
3. Production TLS certificates and host names (`sites-tls/tls.conf`), or TLS at the client's load
   balancer with `GEO_TRUSTED_PROXY_HOPS` and nginx `real_ip` set accordingly.
4. Rotate all staging secrets before go-live (`docs/deployment.md`, "Rotating secrets").
