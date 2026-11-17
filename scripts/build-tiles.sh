#!/usr/bin/env bash
# Build the basemap PMTiles file served by the gateway at /tiles/basemap.pmtiles.
# Map data: OpenStreetMap (ODbL), packaged daily by Protomaps (https://maps.protomaps.com/builds).
#
#   make tiles                                   # local default: Maharashtra, zoom 0-14 (~285 MB)
#   TILES_AREA=india TILES_MAXZOOM=15 make tiles # production: all India (~5.3 GB; zoom 14 ~2.5 GB)
#   TILES_BUILD=20261108 make tiles              # a specific daily build (default: newest found)
set -euo pipefail

AREA="${TILES_AREA:-maharashtra}"
MAXZOOM="${TILES_MAXZOOM:-14}"
OUT="${TILES_OUT:-infra/tiles/basemap.pmtiles}"
case "$AREA" in
  maharashtra) BBOX="72.6,15.6,80.9,22.1" ;;
  india)       BBOX="68.1,6.5,97.4,35.7" ;;
  *)           BBOX="$AREA" ;;  # or pass "minLon,minLat,maxLon,maxLat"
esac

./scripts/get-pmtiles.sh >/dev/null
BUILD="${TILES_BUILD:-}"
if [ -z "$BUILD" ]; then  # newest daily build available, looking back up to 10 days
  for i in $(seq 1 10); do
    d="$(date -u -v-"${i}"d +%Y%m%d 2>/dev/null || date -u -d "-${i} day" +%Y%m%d)"
    if curl -fsI "https://build.protomaps.com/${d}.pmtiles" >/dev/null 2>&1; then BUILD="$d"; break; fi
  done
fi
[ -n "$BUILD" ] || { echo "No Protomaps build found in the last 10 days" >&2; exit 1; }

echo "Extracting ${AREA} (bbox ${BBOX}, zoom 0-${MAXZOOM}) from build ${BUILD} into ${OUT}"
mkdir -p "$(dirname "$OUT")"
./tools/pmtiles/pmtiles extract "https://build.protomaps.com/${BUILD}.pmtiles" "${OUT}.tmp" \
  --bbox="$BBOX" --maxzoom="$MAXZOOM"
mv "${OUT}.tmp" "$OUT"
./tools/pmtiles/pmtiles show "$OUT" | head -20
