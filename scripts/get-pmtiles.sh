#!/usr/bin/env bash
# Download the open-source pmtiles CLI (BSD-3, https://github.com/protomaps/go-pmtiles) into
# tools/pmtiles/ (git-ignored, not installed system-wide) and verify its SHA-256 before use.
set -euo pipefail

VERSION="1.31.2"
DEST="tools/pmtiles"
case "$(uname -s)-$(uname -m)" in
  Darwin-arm64)  FILE="go-pmtiles-${VERSION}_Darwin_arm64.zip";    SHA="40528f7f616fcbf91207cd48c8fc023d213f6d86c0cbf1f748732803d1880f3d" ;;
  Darwin-x86_64) FILE="go-pmtiles-${VERSION}_Darwin_x86_64.zip";   SHA="1f0dc02eee6c58312dd6c509faee1b5c32f0596568af1bf51f1b034e7a88a65b" ;;
  Linux-aarch64|Linux-arm64) FILE="go-pmtiles_${VERSION}_Linux_arm64.tar.gz"; SHA="f8bd47e7ea866863489cad588fbaf2f31f42e5821f7a03f009b3769f05801cb1" ;;
  Linux-x86_64)  FILE="go-pmtiles_${VERSION}_Linux_x86_64.tar.gz"; SHA="3ed7dbf4ec2e6dfe5e25b6f70d1ffc932729f93c86db353bf514dd71010a312f" ;;
  *) echo "Unsupported platform $(uname -s)-$(uname -m)" >&2; exit 1 ;;
esac

if [ -x "$DEST/pmtiles" ] && "$DEST/pmtiles" version | grep -q "pmtiles ${VERSION}"; then
  echo "pmtiles ${VERSION} already in ${DEST}"; exit 0
fi

TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
curl -fsSL -o "$TMP/$FILE" "https://github.com/protomaps/go-pmtiles/releases/download/v${VERSION}/${FILE}"
ACTUAL="$(shasum -a 256 "$TMP/$FILE" 2>/dev/null || sha256sum "$TMP/$FILE")"
if [ "${ACTUAL%% *}" != "$SHA" ]; then
  echo "Checksum mismatch for ${FILE}: refusing to use it" >&2; exit 1
fi
mkdir -p "$TMP/x" "$DEST"
case "$FILE" in *.zip) unzip -q "$TMP/$FILE" -d "$TMP/x" ;; *) tar -xzf "$TMP/$FILE" -C "$TMP/x" ;; esac
install -m 0755 "$TMP/x/pmtiles" "$DEST/pmtiles"
"$DEST/pmtiles" version
