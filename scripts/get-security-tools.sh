#!/usr/bin/env bash
# Download the scanners used by `make security-scan` (E14-4) into tools/ (git-ignored, nothing is
# installed system-wide) and verify each SHA-256 before use. CI uses the same script, so local and
# CI runs use identical, pinned binaries (no third-party GitHub Actions).
#   Trivy (Apache-2.0)  https://github.com/aquasecurity/trivy   - image vulnerabilities
#   gitleaks (MIT)      https://github.com/gitleaks/gitleaks    - committed secrets
# Versions: Trivy 0.76.1 (not affected by GHSA-69fq-xp46-6x23, the March 2026 compromise of
# 0.69.4 and older trivy-action/setup-trivy; nor by the later path-traversal advisories, fixed by
# 0.72). gitleaks 8.30.1 has no advisories. Update by changing VERSION + SHA from the release's
# checksums file, a couple of weeks after a release.
set -euo pipefail

TRIVY_VERSION="0.76.1"
GITLEAKS_VERSION="8.30.1"
DEST="tools/security"

case "$(uname -s)-$(uname -m)" in
  Darwin-arm64)
    TRIVY_FILE="trivy_${TRIVY_VERSION}_macOS-ARM64.tar.gz"
    TRIVY_SHA="11a9b6cd2752011b54f01ea4bd0dbfa9f0c41dc6538d5a3f9d23955f471bf4e5"
    GITLEAKS_FILE="gitleaks_${GITLEAKS_VERSION}_darwin_arm64.tar.gz"
    GITLEAKS_SHA="b40ab0ae55c505963e365f271a8d3846efbc170aa17f2607f13df610a9aeb6a5" ;;
  Darwin-x86_64)
    TRIVY_FILE="trivy_${TRIVY_VERSION}_macOS-64bit.tar.gz"
    TRIVY_SHA="7aa762eacd582052d053b62dcf972a1ab058abe39a57ccae234ed8894945b6b7"
    GITLEAKS_FILE="gitleaks_${GITLEAKS_VERSION}_darwin_x64.tar.gz"
    GITLEAKS_SHA="dfe101a4db2255fc85120ac7f3d25e4342c3c20cf749f2c20a18081af1952709" ;;
  Linux-aarch64|Linux-arm64)
    TRIVY_FILE="trivy_${TRIVY_VERSION}_Linux-ARM64.tar.gz"
    TRIVY_SHA="e174dff2a6dba5e3ae41f8d0537a6324405bd08132497340304c6b20e0f16a1f"
    GITLEAKS_FILE="gitleaks_${GITLEAKS_VERSION}_linux_arm64.tar.gz"
    GITLEAKS_SHA="e4a487ee7ccd7d3a7f7ec08657610aa3606637dab924210b3aee62570fb4b080" ;;
  Linux-x86_64)
    TRIVY_FILE="trivy_${TRIVY_VERSION}_Linux-64bit.tar.gz"
    TRIVY_SHA="c7cbe3137fb8a48a17574bede3dd6beb16742d1e9772929940fc90082c39d9c0"
    GITLEAKS_FILE="gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz"
    GITLEAKS_SHA="551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb" ;;
  *) echo "Unsupported platform $(uname -s)-$(uname -m)" >&2; exit 1 ;;
esac

TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
mkdir -p "$DEST"

fetch() {  # name url file sha
  local name="$1" url="$2" file="$3" sha="$4" actual
  curl -fsSL -o "$TMP/$file" "$url/$file"
  actual="$(shasum -a 256 "$TMP/$file" 2>/dev/null || sha256sum "$TMP/$file")"
  if [ "${actual%% *}" != "$sha" ]; then
    echo "Checksum mismatch for ${file}: refusing to use it" >&2; exit 1
  fi
  mkdir -p "$TMP/$name"
  tar -xzf "$TMP/$file" -C "$TMP/$name" "$name"
  install -m 0755 "$TMP/$name/$name" "$DEST/$name"
}

if [ -x "$DEST/trivy" ] && "$DEST/trivy" --version | grep -q "Version: ${TRIVY_VERSION}$"; then
  echo "trivy ${TRIVY_VERSION} already in ${DEST}"
else
  fetch trivy "https://github.com/aquasecurity/trivy/releases/download/v${TRIVY_VERSION}" \
    "$TRIVY_FILE" "$TRIVY_SHA"
fi
if [ -x "$DEST/gitleaks" ] && "$DEST/gitleaks" version | grep -q "${GITLEAKS_VERSION}"; then
  echo "gitleaks ${GITLEAKS_VERSION} already in ${DEST}"
else
  fetch gitleaks "https://github.com/gitleaks/gitleaks/releases/download/v${GITLEAKS_VERSION}" \
    "$GITLEAKS_FILE" "$GITLEAKS_SHA"
fi
"$DEST/trivy" --version | head -1
echo "gitleaks $("$DEST/gitleaks" version)"
