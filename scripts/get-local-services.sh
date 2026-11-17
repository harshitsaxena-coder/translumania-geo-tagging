#!/usr/bin/env bash
# Download the two helper services used for native (no Docker) development into tools/ (git-ignored,
# nothing installed system-wide), verifying each SHA-256 (from GitHub's release asset digests):
#   SeaweedFS 4.50 (Apache-2.0) - S3-compatible photo storage, same version as infra/backend.compose.yml
#   Mailpit v1.32.0 (MIT)       - local email inbox for alert emails, same version as compose
set -euo pipefail

WEED_VERSION="4.50"
MAILPIT_VERSION="1.32.0"
DEST="tools/local"

case "$(uname -s)-$(uname -m)" in
  Darwin-arm64)
    WEED_FILE="darwin_arm64.tar.gz"
    WEED_SHA="97514d9e704dec19ea9258b3b93766b5613d954a3740e9e868e88c5cfbfaf10e"
    MAILPIT_FILE="mailpit-darwin-arm64.tar.gz"
    MAILPIT_SHA="23709bd727f20da2290de6a2a40c4685c48a3127586d77370efd1a3a595f9ef6" ;;
  Darwin-x86_64)
    WEED_FILE="darwin_amd64.tar.gz"
    WEED_SHA="b5bb26688733d720af06c29f78e4ee795d92e8f0dae5000f3f198e648f14ac33"
    MAILPIT_FILE="mailpit-darwin-amd64.tar.gz"
    MAILPIT_SHA="d7f3d0964cd2ea4c2a7d10660a12e02876718e67d88ced390d9cd90350a453da" ;;
  Linux-aarch64|Linux-arm64)
    WEED_FILE="linux_arm64.tar.gz"
    WEED_SHA="8bbd74337e233dbcbdc65e765f937a7334acc588ebb09dc0136b8692d9380311"
    MAILPIT_FILE="mailpit-linux-arm64.tar.gz"
    MAILPIT_SHA="e1e45d1dc72bd497fb262a1e4100178eee057c42c5fc36d143eb8621769e1137" ;;
  Linux-x86_64)
    WEED_FILE="linux_amd64.tar.gz"
    WEED_SHA="8fc88061421a74d1cd486d1cd9dc5874d6495f9ed17fed8fa677bb16bd195b07"
    MAILPIT_FILE="mailpit-linux-amd64.tar.gz"
    MAILPIT_SHA="4b5993c978e8604c70d43927e2ad103b311bba3b1822fa0cf1d4ee4ec890a93c" ;;
  *) echo "Unsupported platform $(uname -s)-$(uname -m)" >&2; exit 1 ;;
esac

TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
mkdir -p "$DEST"

fetch() {  # binary url file sha
  local bin="$1" url="$2" file="$3" sha="$4" actual
  curl -fsSL -o "$TMP/$file" "$url/$file"
  actual="$(shasum -a 256 "$TMP/$file" 2>/dev/null || sha256sum "$TMP/$file")"
  if [ "${actual%% *}" != "$sha" ]; then
    echo "Checksum mismatch for ${file}: refusing to use it" >&2; exit 1
  fi
  mkdir -p "$TMP/$bin"
  tar -xzf "$TMP/$file" -C "$TMP/$bin" "$bin"
  install -m 0755 "$TMP/$bin/$bin" "$DEST/$bin"
}

# Capture output first: with pipefail, "cmd | grep -q" can fail on SIGPIPE.
weed_version() { [ -x "$DEST/weed" ] && "$DEST/weed" version 2>/dev/null || true; }
mailpit_version() { [ -x "$DEST/mailpit" ] && "$DEST/mailpit" version 2>/dev/null || true; }

if [[ "$(weed_version)" == *" ${WEED_VERSION} "* ]]; then
  echo "seaweedfs ${WEED_VERSION} already in ${DEST}"
else
  fetch weed "https://github.com/seaweedfs/seaweedfs/releases/download/${WEED_VERSION}" \
    "$WEED_FILE" "$WEED_SHA"
fi
if [[ "$(mailpit_version)" == *"v${MAILPIT_VERSION}"* ]]; then
  echo "mailpit ${MAILPIT_VERSION} already in ${DEST}"
else
  fetch mailpit "https://github.com/axllent/mailpit/releases/download/v${MAILPIT_VERSION}" \
    "$MAILPIT_FILE" "$MAILPIT_SHA"
fi
w="$(weed_version)"; echo "seaweedfs: ${w##*$'\n'}"
m="$(mailpit_version)"; echo "mailpit: ${m%%$'\n'*}"
