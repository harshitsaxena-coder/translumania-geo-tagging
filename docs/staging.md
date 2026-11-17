# Staging server (E1-13)

A single Ubuntu VM runs the same Docker stack as production, with TLS at the gateway. Every push
to `main` that passes CI is built, pushed to GitHub's container registry and rolled out by
`.github/workflows/deploy-staging.yml`. The workflow does nothing until the repository variable
`STAGING_HOST` is set, so everything below can be prepared before the server exists.

## What is needed (send to whoever provides the server)

| Item | Recommendation |
|---|---|
| VM | Ubuntu 24.04 LTS, 4 vCPU, 8 GB RAM, 80 GB SSD (vision OCR needs ~1.5 GB; map tiles ~5 GB for all India) |
| Network | Public IPv4; inbound 22 (SSH, ideally from our office/VPN only), 80, 443; outbound HTTPS |
| DNS | Two names pointing at the VM, e.g. `admin-staging.<domain>` (dashboard) and `tags-staging.<domain>` (field app) |
| Certificates | For both names (Let's Encrypt is fine; see below) |
| Email (optional) | An SMTP relay account with TLS for alert emails; without it, emails stay off on staging |

## One-time setup

1. **Deploy key** (on your machine): `ssh-keygen -t ed25519 -f geo-staging-deploy -C deploy@geo-tagging -N ""`.
2. **Provision** (on the server, as root): copy `scripts/provision-staging.sh` and run
   `sudo bash provision-staging.sh "$(cat geo-staging-deploy.pub)"`. It installs Docker from
   Docker's repository, creates the `deploy` user, opens only 22/80/443 (ufw), enables automatic
   security updates and fail2ban, and switches SSH to keys only.
   _Prepared and syntax-checked; it will be run for the first time on the real server._
3. **Certificates** into `/etc/geo/tls/admin/` and `/etc/geo/tls/field/` as `fullchain.pem` and
   `privkey.pem` (readable by uid 101). With Let's Encrypt, before the first deploy:
   `sudo apt install certbot` then, for each name,
   `sudo certbot certonly --standalone -d admin-staging.<domain>` and copy (or symlink) the files.
   Renewal: `certbot renew` with
   `--pre-hook "docker compose -f /opt/geo-tagging/infra/docker-compose.yml stop gateway"` and a
   post-hook that copies the files and starts the gateway again.
4. **Host names**: after the first deploy copies `infra/nginx/sites-tls/tls.conf` to the server,
   edit `/opt/geo-tagging/infra/nginx/sites-tls/tls.conf` there and replace `admin.example.com` /
   `tags.example.com` with the real names (later deploys keep the server's copy).
5. **Secrets**: create `/opt/geo-tagging/infra/.env` on the server from `infra/.env.staging.example`
   (owner `deploy`, mode 600). Generate every secret with `openssl rand -base64 48`. The API refuses
   to start with development values, so mistakes show up immediately.
6. **GitHub** (repository → Settings):
   - Variables: `STAGING_HOST` (the server's address), `STAGING_ADMIN_URL`
     (`https://admin-staging.<domain>`), `STAGING_FIELD_URL` (`https://tags-staging.<domain>`).
   - Environment `staging` with secrets: `STAGING_SSH_KEY` (contents of `geo-staging-deploy`) and
     `STAGING_KNOWN_HOSTS` (output of `ssh-keyscan -t ed25519 <server>`, checked against the
     server's own fingerprint: no trust-on-first-use).
   - Optional: require a reviewer on the `staging` environment.
7. **First deploy**: Actions → "Deploy to staging" → Run workflow (or push to `main`).
8. **First admin**: `ssh deploy@<server>` then
   `cd /opt/geo-tagging/infra && docker compose exec -e GEO_BOOTSTRAP_PASSWORD api python -m app.cli create-admin --email … --name …`
   (export `GEO_BOOTSTRAP_PASSWORD` in that shell first; never on the command line).
9. **Map tiles** (optional on staging): copy `infra/tiles/basemap.pmtiles` from a machine that ran
   `make tiles` into `/opt/geo-tagging/infra/tiles/`.

## What each deploy does

1. Builds `geo-tagging-api`, `-vision` and `-gateway`, tagged with the commit, and pushes them to
   `ghcr.io/<owner>/`.
2. Copies the compose files, Postgres init and allowlist to `/opt/geo-tagging/infra/` (the server's
   `.env`, certificates and `sites-tls` are never overwritten).
3. Logs in to the registry (token via stdin), pulls, `up -d --no-build`: the `migrate` job runs
   `alembic upgrade head` before the API starts; a failed migration stops the rollout with the old
   containers still running.
4. Smoke test over HTTPS: both apps answer 200, the API answers 401 without sign-in, HSTS is sent.

## Operating it

- Logs: `docker compose -f docker-compose.yml -f docker-compose.tls.yml -f docker-compose.images.yml logs -f api`
  (in `/opt/geo-tagging/infra`, with the same `GEO_IMAGE_*` and `TLS_CERT_DIR` exported, or use
  `docker logs geo-tagging-api-1`).
- Roll back: re-run "Deploy to staging" from an earlier commit (Actions → the run → Re-run), or on
  the server export `GEO_IMAGE_TAG=<older sha>` and run the same `up -d --no-build`. Migrations are
  forward-only; a rollback across a migration needs a database restore.
- Data retention clean-up: add a daily cron for `docker compose … exec -T api python -m app.cli purge-expired`
  and `flag-overdue`, and hourly `cleanup-uploads` (see `docs/deployment.md` item 8).
- Backups: nightly `docker compose … exec -T postgres pg_dump -U postgres geo | gzip > …` kept off
  the server; test a restore.
