import { importLibrary, setOptions } from "@googlemaps/js-api-loader";
import { MarkerClusterer, type Renderer } from "@googlemaps/markerclusterer";
import { useEffect, useEffectEvent, useRef, useState } from "react";

import {
  colour,
  INDIA_CENTRE,
  popupContent,
  worstTone,
  type MapCircle,
  type MapMarker,
} from "./mapShared";
import { googleMapId, googleMapsKey, onGoogleAuthFailure } from "./mapProvider";

interface Libraries {
  maps: google.maps.MapsLibrary;
  marker: google.maps.MarkerLibrary;
}

let loading: Promise<Libraries> | null = null;

/** Loads the Maps JavaScript API once per page (E13-4). */
function loadGoogle(): Promise<Libraries> {
  loading ??= (async () => {
    setOptions({ key: googleMapsKey(), v: "weekly", language: "en", region: "IN" });
    const [maps, marker] = await Promise.all([importLibrary("maps"), importLibrary("marker")]);
    return { maps, marker };
  })();
  loading.catch(() => {
    loading = null; // a later map may try again
  });
  return loading;
}

function dot(tone: MapMarker["tone"], emphasis?: boolean): HTMLElement {
  const el = document.createElement("div");
  el.className = `gmap-dot${emphasis ? " gmap-dot-big" : ""}`;
  el.style.background = colour(tone);
  return el;
}

/**
 * Google Maps version of the dashboard map (E13-4): same props and behaviour as the OpenStreetMap
 * one (status dots, clusters coloured by their worst status, allowed-distance circles, popups that
 * open a console, fit to content), plus a Map / Satellite switch. Calls `onFailure` if Google can't
 * be loaded or refuses the key, so the dashboard falls back to OpenStreetMap.
 */
export function GoogleConsoleMap({
  markers,
  circles = [],
  cluster = false,
  height = 420,
  label,
  onSelect,
  onFailure,
}: {
  markers: MapMarker[];
  circles?: MapCircle[];
  cluster?: boolean;
  height?: number;
  label: string;
  onSelect?: (id: string) => void;
  onFailure: () => void;
}) {
  const element = useRef<HTMLDivElement>(null);
  const [libs, setLibs] = useState<Libraries | null>(null);
  const map = useRef<google.maps.Map | null>(null);
  const select = useEffectEvent((id: string) => onSelect?.(id));
  const fail = useEffectEvent(() => {
    onFailure();
  });

  // Load the API (or report failure), and listen for Google refusing the key.
  useEffect(() => {
    let alive = true;
    const unsubscribe = onGoogleAuthFailure(() => {
      if (alive) fail();
    });
    loadGoogle().then(
      (loaded) => {
        if (alive) setLibs(loaded);
      },
      () => {
        if (alive) fail();
      },
    );
    return () => {
      alive = false;
      unsubscribe();
    };
  }, []);

  // Create the map once the API is there.
  useEffect(() => {
    if (!libs || !element.current || map.current) return;
    map.current = new libs.maps.Map(element.current, {
      center: INDIA_CENTRE,
      zoom: 5,
      mapId: googleMapId(),
      mapTypeControl: true,
      streetViewControl: false,
      clickableIcons: false, // no Google place pop-ups over our consoles
      gestureHandling: "cooperative",
    });
  }, [libs]);

  // Draw markers, clusters and circles; fit the view to them.
  useEffect(() => {
    const instance = map.current;
    if (!libs || !instance) return;
    const info = new libs.maps.InfoWindow();
    const bounds = new google.maps.LatLngBounds();
    const drawn: google.maps.Circle[] = circles.map((c) => {
      const circle = new libs.maps.Circle({
        map: instance,
        center: { lat: c.lat, lng: c.lng },
        radius: c.radiusM,
        strokeColor: "#0B5B53",
        strokeWeight: 2,
        fillColor: "#00BFA5",
        fillOpacity: 0.12,
      });
      circle.addListener("click", () => {
        const text = document.createElement("div");
        text.className = "map-popup";
        text.textContent = c.label;
        info.setContent(text);
        info.setPosition({ lat: c.lat, lng: c.lng });
        info.open({ map: instance });
      });
      const area = circle.getBounds();
      if (area) bounds.union(area);
      return circle;
    });

    const tones = new WeakMap<google.maps.marker.AdvancedMarkerElement, MapMarker["tone"]>();
    const pins = [...markers]
      .sort((a, b) => Number(a.emphasis) - Number(b.emphasis))
      .map((m) => {
        const pin = new libs.marker.AdvancedMarkerElement({
          position: { lat: m.lat, lng: m.lng },
          content: dot(m.tone, m.emphasis),
          title: m.detail ? `${m.title} · ${m.detail}` : m.title,
          zIndex: m.emphasis ? 2 : 1,
          gmpClickable: true,
          map: cluster ? null : instance,
        });
        tones.set(pin, m.tone);
        pin.addEventListener("gmp-click", () => {
          info.setContent(popupContent(m, onSelect ? select : undefined));
          info.open({ map: instance, anchor: pin });
        });
        bounds.extend({ lat: m.lat, lng: m.lng });
        return pin;
      });

    let clusterer: MarkerClusterer | null = null;
    if (cluster) {
      const renderer: Renderer = {
        render: ({ count, position, markers: grouped }) => {
          const tone = worstTone(
            grouped.map(
              (p) => tones.get(p as google.maps.marker.AdvancedMarkerElement) ?? "neutral",
            ),
          );
          const bubble = document.createElement("div");
          bubble.className = "gmap-cluster";
          bubble.style.background = colour(tone);
          bubble.textContent = String(count);
          return new libs.marker.AdvancedMarkerElement({
            position,
            content: bubble,
            title: `${count} consoles`,
            zIndex: 1000 + count,
          });
        },
      };
      clusterer = new MarkerClusterer({ map: instance, markers: pins, renderer });
    }

    if (!bounds.isEmpty()) {
      instance.fitBounds(bounds, 32);
      const once = instance.addListener("idle", () => {
        once.remove();
        if ((instance.getZoom() ?? 0) > 17) instance.setZoom(17);
      });
    }

    return () => {
      info.close();
      clusterer?.clearMarkers();
      for (const pin of pins) pin.map = null;
      for (const circle of drawn) circle.setMap(null);
    };
  }, [libs, markers, circles, cluster, onSelect]);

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
