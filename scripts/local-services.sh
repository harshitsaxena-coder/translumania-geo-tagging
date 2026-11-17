#!/usr/bin/env bash
# Native (no Docker) helper services for development: SeaweedFS (S3 on 127.0.0.1:8333) and Mailpit
# (SMTP 127.0.0.1:1025, inbox http://localhost:8025). Data lives in .local-data/ (git-ignored).
# Usage: ./scripts/local-services.sh start|stop|status
# Postgres runs natively (Homebrew). The API, vision service and apps run from their folders
# (README "Run natively"). Uses far less memory than the Docker VM on an 8 GB Mac.
set -euo pipefail

cd "$(dirname "$0")/.."
DATA=".local-data"
BIN="tools/local"
# Local development placeholders (public; the API refuses them in staging/production).
S3_KEY="${GEO_S3_ACCESS_KEY_ID:-local-dev-s3-key}"
S3_SECRET="${GEO_S3_SECRET_ACCESS_KEY:-local-dev-s3-secret-change-me-0123456789}"

running() { [ -f "$DATA/$1.pid" ] && kill -0 "$(cat "$DATA/$1.pid")" 2>/dev/null; }

start() {
  ./scripts/get-local-services.sh >/dev/null
  mkdir -p "$DATA/seaweedfs" "$DATA/logs"
  if running seaweedfs; then
    echo "seaweedfs already running"
  else
    umask 077
    printf '{"identities":[{"name":"dev","credentials":[{"accessKey":"%s","secretKey":"%s"}],"actions":["Admin","Read","Write","List","Tagging"]}]}\n' \
      "$S3_KEY" "$S3_SECRET" > "$DATA/s3.json"
    # Volume server off 8080 (the gateway's port); everything bound to localhost only.
    nohup "$BIN/weed" server -dir="$DATA/seaweedfs" -ip=127.0.0.1 -ip.bind=127.0.0.1 \
      -volume.port=8340 -s3 -s3.port=8333 -s3.config="$DATA/s3.json" \
      -master.volumeSizeLimitMB=256 -master.telemetry=false \
      > "$DATA/logs/seaweedfs.log" 2>&1 &
    echo $! > "$DATA/seaweedfs.pid"
    echo "seaweedfs started (S3 http://127.0.0.1:8333)"
  fi
  if running mailpit; then
    echo "mailpit already running"
  else
    nohup "$BIN/mailpit" --smtp 127.0.0.1:1025 --listen 127.0.0.1:8025 \
      --database "$DATA/mailpit.db" > "$DATA/logs/mailpit.log" 2>&1 &
    echo $! > "$DATA/mailpit.pid"
    echo "mailpit started (inbox http://localhost:8025)"
  fi
  # Wait until S3 answers, then make sure the bucket exists.
  for _ in $(seq 1 30); do
    curl -s -o /dev/null http://127.0.0.1:8333/ && break
    sleep 1
  done
  (cd services/api && uv run python -m app.cli init-storage)
}

stop() {
  for svc in seaweedfs mailpit; do
    if running "$svc"; then
      kill "$(cat "$DATA/$svc.pid")" && echo "$svc stopped"
    fi
    rm -f "$DATA/$svc.pid"
  done
}

status() {
  for svc in seaweedfs mailpit; do
    if running "$svc"; then echo "$svc: running (pid $(cat "$DATA/$svc.pid"))"; else echo "$svc: stopped"; fi
  done
}

case "${1:-status}" in
  start) start ;;
  stop) stop ;;
  status) status ;;
  *) echo "usage: $0 start|stop|status" >&2; exit 2 ;;
esac
