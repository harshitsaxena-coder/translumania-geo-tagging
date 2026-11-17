import "leaflet/dist/leaflet.css";
import "leaflet.markercluster/dist/MarkerCluster.css";

import L from "leaflet";
import "leaflet.markercluster";
import { leafletLayer } from "protomaps-leaflet";
import { useEffect, useEffectEvent, useRef } from "react";

import { colour, INDIA_CENTRE, popupContent, type MapCircle, type MapMarker } from "./mapShared";

/** Same-origin basemap file served by the gateway (`make tiles`); maps work without API keys. */
export const TILES_URL = "/tiles/basemap.pmtiles";
const TILES_MAX_ZOOM = 14; // the extract's highest zoom; deeper zooms stretch it
const ATTRIBUTION =
  '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors · <a href="https://protomaps.com" target="_blank" rel="noopener noreferrer">Protomaps</a>';

export type { MapCircle, MapMarker } from "./mapShared";

/**
 * Leaflet map on our own OpenStreetMap tiles (E12-6, E13-3): status-coloured console dots
 * (optionally clustered), allowed-distance circles, popups that can open a console. Fits itself
 * to what it shows. Admin dashboard only.
 */
export function ConsoleMap({
  markers,
  circles = [],
  cluster = false,
  height = 420,
  label,
  onSelect,
}: {
  markers: MapMarker[];
  circles?: MapCircle[];
  cluster?: boolean;
  height?: number;
  /** Describes the map for screen readers. */
  label: string;
  onSelect?: (id: string) => void;
}) {
  const element = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const overlay = useRef<L.LayerGroup | null>(null);

  // Create the map once.
  useEffect(() => {
    if (!element.current || map.current) return;
    const instance = L.map(element.current, {
      center: [INDIA_CENTRE.lat, INDIA_CENTRE.lng],
      zoom: 5,
      maxZoom: 18,
      attributionControl: false,
      zoomControl: true,
    });
    L.control.attribution({ prefix: false }).addTo(instance); // filled by the basemap layer
    // protomaps-leaflet returns a Leaflet GridLayer subclass, typed loosely by the library.
    const basemap = leafletLayer({
      url: TILES_URL,
      flavor: "light",
      lang: "en",
      maxDataZoom: TILES_MAX_ZOOM,
      attribution: ATTRIBUTION, // replaces the library's default, so the credit shows once
    }) as unknown as L.GridLayer;
    basemap.addTo(instance);
    overlay.current = L.layerGroup().addTo(instance);
    map.current = instance;
    return () => {
      instance.remove();
      map.current = null;
      overlay.current = null;
    };
  }, []);

  const select = useEffectEvent((id: string) => onSelect?.(id));

  // Redraw markers and circles whenever they change, then fit the view to them.
  useEffect(() => {
    const instance = map.current;
    const group = overlay.current;
    if (!instance || !group) return;
    group.clearLayers();
    const bounds = L.latLngBounds([]);

    for (const c of circles) {
      L.circle([c.lat, c.lng], {
        radius: c.radiusM,
        color: "#0B5B53",
        weight: 2,
        fillColor: "#00BFA5",
        fillOpacity: 0.12,
      })
        .bindTooltip(c.label)
        .addTo(group);
      bounds.extend(L.latLng(c.lat, c.lng).toBounds(c.radiusM * 2));
    }

    const container = cluster
      ? L.markerClusterGroup({ showCoverageOnHover: false, maxClusterRadius: 50 })
      : L.layerGroup();
    for (const m of [...markers].sort((a, b) => Number(a.emphasis) - Number(b.emphasis))) {
      L.circleMarker([m.lat, m.lng], {
        radius: m.emphasis ? 9 : 7,
        color: "#FFFFFF",
        weight: 2,
        fillColor: colour(m.tone),
        fillOpacity: 1,
      })
        .bindPopup(popupContent(m, onSelect ? select : undefined))
        .addTo(container);
      bounds.extend([m.lat, m.lng]);
    }
    container.addTo(group);

    if (bounds.isValid()) instance.fitBounds(bounds, { padding: [32, 32], maxZoom: 17 });
  }, [markers, circles, cluster, onSelect]);

  return (
    <div
      ref={element}
      className="console-map"
      style={{ height }}
      role="region"
      aria-label={label}
    />
  );
}
