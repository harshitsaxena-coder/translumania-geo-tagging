#!/usr/bin/env bash
# Security scans (E14-4). Fails on:
#   - any secret found by gitleaks (git history when .git exists, otherwise the working files);
#   - any HIGH/CRITICAL vulnerability with a fix available in the four images (Trivy).
# Usage: ./scripts/security-scan.sh [secrets|images|all]   (images must be built: `make up`)
# Allow-listed findings live in .gitleaks.toml and .trivyignore, each with a reason.
set -euo pipefail

cd "$(dirname "$0")/.."
./scripts/get-security-tools.sh >/dev/null
BIN="tools/security"
WHAT="${1:-all}"
IMAGES="${SCAN_IMAGES:-geo-tagging-api geo-tagging-vision geo-tagging-api-gateway geo-tagging-web}"

scan_secrets() {
  echo "== secrets (gitleaks)"
  if [ -d .git ]; then
    "$BIN/gitleaks" git --config .gitleaks.toml --redact --no-banner .
  else
    "$BIN/gitleaks" dir --config .gitleaks.toml --redact --no-banner .
  fi
}

scan_images() {
  export TRIVY_CACHE_DIR="${TRIVY_CACHE_DIR:-$PWD/tools/security/cache}"
  for image in $IMAGES; do
    echo "== image $image (trivy: HIGH/CRITICAL with a fix)"
    "$BIN/trivy" image --quiet --scanners vuln --severity HIGH,CRITICAL --ignore-unfixed \
      --ignorefile .trivyignore --exit-code 1 "$image"
  done
}

case "$WHAT" in
  secrets) scan_secrets ;;
  images) scan_images ;;
  all) scan_secrets; scan_images ;;
  *) echo "usage: $0 [secrets|images|all]" >&2; exit 2 ;;
esac
echo "security scan: OK ($WHAT)"
