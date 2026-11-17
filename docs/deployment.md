# Deployment notes (client infrastructure)

Status: sprint 1. Expanded into a full runbook in task E16.

## Components

Two services, deployed separately (E1-14): **backend** (`infra/backend.compose.yml`) and
**frontend** (`infra/frontend.compose.yml`). See TECHNICAL_GUIDE "Backend and frontend services".

| Service | Image | Public? | Scaling |
|---|---|---|---|
| web (frontend) | `infra/nginx/Dockerfile`: both apps + web server | Yes (the apps' addresses) | 1–2 |
| api-gateway (backend) | `infra/nginx/Dockerfile.api` | Only to the web server (same server: Docker network; own server: HTTPS, firewall to the web server) | 1–2 |
| api | `services/api/Dockerfile` | No | 2+ replicas, stateless (`WEB_CONCURRENCY` workers each) |
| vision | `services/vision/Dockerfile` | No (internal network only) | 1+ |
| migrate | same image as api, `alembic upgrade head` | No | one-shot per release |
| postgres | managed PostgreSQL 16 preferred | No | client-managed |

## Production checklist

1. **Secrets**: `GEO_JWT_SECRET`, `GEO_VISION_SHARED_SECRET`, `GEO_S3_SECRET_ACCESS_KEY` must be 32+
   random characters (`openssl rand -base64 48`). The API and vision service refuse to start in
   `staging`/`production` with weak or development values, the development DB password, the
   development storage key, http origins or http public URLs. Keep secrets in the platform's secret
   store / environment, never in images or the repository (CI runs gitleaks). See "Rotating secrets".
2. **Database roles**: create `geo_owner` (owns schema; used only by the migrate job) and `geo_app`
   (data access only). See `infra/postgres/init/01-roles.sh` for the exact grants.
3. **TLS** (E14-1), one of:
   - **At the web server:** edit `infra/nginx/sites-tls/tls.conf` (the real admin and tag host names),
     put `admin/fullchain.pem`, `admin/privkey.pem`, `field/fullchain.pem`, `field/privkey.pem` in a
     directory readable by uid 101, then
     `TLS_CERT_DIR=/etc/geo/tls docker compose -f frontend.compose.yml -f frontend.tls.yml up -d`.
     Backend on its own server: also `api/fullchain.pem` + `api/privkey.pem`, a trusted-proxies file
     with the web server's address (copy `infra/nginx/trusted-proxies/default.conf`), then
     `TLS_CERT_DIR=… TRUSTED_PROXIES_FILE=… docker compose -f backend.compose.yml -f backend.tls.yml up -d`,
     and on the frontend set `BACKEND_SCHEME=https BACKEND_HOST=api.<domain> BACKEND_PORT=443`.
     HTTP redirects to HTTPS, TLS 1.2/1.3 only, HSTS (2 years) is sent, unknown host names are refused.
     Check with `make check-gateway` and https://www.ssllabs.com/ssltest/ (expect A or A+). Renew
     certificates before expiry and restart the gateway.
   - **At the client's load balancer:** keep the plain-HTTP gateway behind it, let the balancer send
     HSTS, set `GEO_TRUSTED_PROXY_HOPS=2`, and add `set_real_ip_from <balancer CIDR>;
     real_ip_header X-Forwarded-For;` to the web server so rate limits and the allowlist see visitors.
   Either way `GEO_REFRESH_COOKIE_SECURE=true` (enforced outside local/test).
4. **CORS / origins**: `GEO_CORS_ORIGINS` = the exact admin and field origins
   (e.g. `["https://admin.geotag.<domain>","https://geotag.<domain>"]`).
5. **Proxy hops**: `GEO_TRUSTED_PROXY_HOPS` = number of reverse proxies in front of the API that append
   `X-Forwarded-For` (1 for gateway only; 2 if a cloud load balancer sits in front).
6. **Admin allowlist** (optional, client decision): copy `infra/nginx/allowlist/admin.example.conf`,
   list the office/VPN networks (`<cidr> 1;`), and start with `ADMIN_ALLOWLIST_FILE=/path/to/it`
   (TLS override) or mount it at `/etc/nginx/allowlist/admin.conf`. Everyone else gets 403 on the
   dashboard; the field app is never restricted.
7. **Backups**: nightly `pg_dump` + point-in-time recovery on the managed database; test a restore.
8. **Scheduled jobs** (api image, cron or the platform's scheduler):
   - `python -m app.cli cleanup-uploads` **hourly**: deletes photos uploaded but never attached to
     a visit after 24 h;
   - `python -m app.cli flag-overdue` **daily**: raises OVERDUE_VISIT alerts for consoles with no
     visit in 60 days (`app_settings.verification.overdue_after_days`);
   - `python -m app.cli purge-expired` **daily**: deletes sent alert messages and long-expired
     sessions per the Settings "Data retention" periods (E14-6; DPDP);
   - only if `GEO_NOTIFY_INTERVAL_SECONDS=0`: `python -m app.cli send-notifications` every minute.
9. **Vision sizing**: ≥ 1.5 GB RAM and 2 CPUs per vision container (OCR peaks at ~600 MB per process).
10. **First admin**: run `python -m app.cli create-admin` in the api image with
   `GEO_BOOTSTRAP_PASSWORD` set in the environment (never on the command line).
11. **Alert notifications** (`docs/notifications.md`): set `GEO_SMTP_*` to the client's SMTP relay
    with TLS (`none` is refused), `GEO_SMTP_FROM` on the client's domain (SPF/DKIM), and
    `GEO_ADMIN_BASE_URL` to the public dashboard URL; optionally `GEO_SMS_GATEWAY_*` (https only).
    Allow outbound traffic from the api container to the SMTP / SMS hosts. Do **not** deploy the
    local Mailpit service. Check with `python -m app.cli test-notification --email … --phone …`.
    Client decision before SMS goes live: phone-SIM gateway (low volume) or a DLT-registered
    provider (India A2P rules).
12. **Map tiles** (E13): build the all-India basemap once per release (or quarterly):
    `TILES_AREA=india TILES_MAXZOOM=15 make tiles` (≈ 5.3 GB; zoom 14 ≈ 2.5 GB) → put
    `basemap.pmtiles` where the gateway mounts `/srv/tiles` (read-only). Serve it with byte ranges
    (the provided `tiles.conf`); behind a CDN, allow `Range` and cache by URL.
13. **Address lookup** (hospital import): set `GEO_GEOCODER_USER_AGENT` with an operator contact
    email (Nominatim policy, ≤ 1 request/s), allow outbound HTTPS to `nominatim.openstreetmap.org`,
    or point `GEO_GEOCODER_URL` at the client's own Nominatim.
14. **Google Maps** (E13-4): put the restricted key and Map ID in the gateway build
    (`VITE_GOOGLE_MAPS_API_KEY`, `VITE_GOOGLE_MAPS_MAP_ID`; staging: GitHub secret/variable). Add the
    production dashboard address to the key's allowed websites and keep the daily quota cap
    (`docs/maps.md`). The OpenStreetMap tiles (item 12) remain the fallback.

## Rotating secrets (E14-3)

Rotate before go-live (staging values must never reach production), when someone with access
leaves, and at least yearly. Generate each value with `openssl rand -base64 48`.

| Secret | How to rotate | Effect |
|---|---|---|
| `GEO_JWT_SECRET` | set the new value, restart the API | current access tokens stop working; the apps renew them automatically with the sign-in cookie, so users stay signed in |
| `GEO_VISION_SHARED_SECRET` | set the same new value on API and vision, restart both together | none |
| Database passwords (`geo_app`, `geo_owner`) | `ALTER ROLE … PASSWORD …`, update `GEO_DATABASE_URL`, restart | none |
| Storage keys (`GEO_S3_*`) | create a new key in the storage service, update, restart, delete the old key | pending uploads (≤ 5 min) may need retrying |
| SMTP / SMS gateway passwords | change at the provider, update `GEO_SMTP_PASSWORD` / `GEO_SMS_GATEWAY_PASSWORD`, restart | none |
| TLS certificates | replace the files in `TLS_CERT_DIR`, restart the gateway | none |

Tag tokens are not secrets you rotate: a lost or copied tag is replaced from the dashboard
(NFC tags → Replace).

## Security checks

- `make security-scan`: gitleaks (committed secrets) + Trivy (HIGH/CRITICAL fixable issues in the
  three images); also in CI. Tools are downloaded into `tools/security` with pinned checksums.
- `make check-gateway`: nginx config valid in HTTP and TLS modes.
- `docs/security-checklist.md`: OWASP ASVS 5.0 Level 1 review; re-run before go-live.

## Release procedure

1. Build and push images (tagged by git SHA).
2. Run the `migrate` job; abort the release if it fails.
3. Roll the `api` and `vision` deployments; the gateway health-checks `/healthz`, readiness `/readyz`.
4. Roll the `gateway` (static assets are content-hashed; `index.html` is served `no-cache`).
