#!/usr/bin/env bash
# One-time setup of a fresh Ubuntu 24.04 staging server for Geo Tagging (E1-13).
# Run as root on the server:   sudo bash provision-staging.sh "<deploy user's SSH public key>"
# Installs Docker from Docker's own apt repository, creates the "deploy" user used by the GitHub
# deploy workflow, opens only SSH/HTTP/HTTPS, turns on automatic security updates and key-only SSH.
# Safe to run again. See docs/staging.md for the steps before and after.
set -euo pipefail

DEPLOY_KEY="${1:?usage: provision-staging.sh \"ssh-ed25519 AAAA... deploy@geo-tagging\"}"
[ "$(id -u)" -eq 0 ] || { echo "Run as root (sudo)." >&2; exit 1; }
. /etc/os-release
[ "${ID:-}" = ubuntu ] || { echo "Expected Ubuntu (found ${ID:-unknown})." >&2; exit 1; }

export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q ca-certificates curl ufw unattended-upgrades fail2ban

# Docker Engine + compose plugin from Docker's signed repository.
install -m 0755 -d /etc/apt/keyrings
if [ ! -f /etc/apt/keyrings/docker.asc ]; then
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
fi
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
  > /etc/apt/sources.list.d/docker.list
apt-get update -q
apt-get install -y -q docker-ce docker-ce-cli containerd.io docker-compose-plugin
systemctl enable --now docker

# Deploy user: runs docker compose, logs in with the deploy key only.
id deploy >/dev/null 2>&1 || useradd --create-home --shell /bin/bash deploy
usermod -aG docker deploy
install -d -m 700 -o deploy -g deploy /home/deploy/.ssh
grep -qxF "$DEPLOY_KEY" /home/deploy/.ssh/authorized_keys 2>/dev/null || \
  echo "$DEPLOY_KEY" >> /home/deploy/.ssh/authorized_keys
chown deploy:deploy /home/deploy/.ssh/authorized_keys
chmod 600 /home/deploy/.ssh/authorized_keys

# App folders: compose files (copied by each deploy), map tiles, TLS certificates (root-owned,
# readable by the gateway's unprivileged user 101).
install -d -o deploy -g deploy /opt/geo-tagging /opt/geo-tagging/infra /opt/geo-tagging/infra/tiles
install -d -m 755 /etc/geo/tls /etc/geo/tls/admin /etc/geo/tls/field
# Backend on its own server (E1-14) only: its API certificate, and the web server's address for
# the API gateway's rate limits (copy infra/nginx/trusted-proxies/default.conf and add it).
install -d -m 755 /etc/geo/tls/api

# SSH: keys only, no root login.
cat > /etc/ssh/sshd_config.d/60-geo-tagging.conf <<'EOF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
EOF
systemctl reload ssh

# Firewall: SSH, HTTP (redirects to HTTPS), HTTPS only.
ufw default deny incoming
ufw default allow outgoing
ufw allow 22/tcp
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable

# Automatic security updates; fail2ban protects SSH.
dpkg-reconfigure -f noninteractive unattended-upgrades
systemctl enable --now fail2ban

echo
echo "Done. Next (docs/staging.md): DNS records, TLS certificates in /etc/geo/tls, the server's"
echo "/opt/geo-tagging/infra/.env, then the GitHub variables and secrets for the deploy workflow."
