/**
 * Which map the dashboard draws (E13-4): Google Maps when a key is configured at build time
 * (VITE_GOOGLE_MAPS_API_KEY), otherwise our own OpenStreetMap tiles. Once Google fails on a page
 * (network, refused key), every map on that page uses OpenStreetMap.
 */
const env = import.meta.env as Record<string, string | undefined>;

export const googleMapsKey = (): string => env.VITE_GOOGLE_MAPS_API_KEY?.trim() ?? "";
export const googleMapId = (): string => env.VITE_GOOGLE_MAPS_MAP_ID?.trim() || "DEMO_MAP_ID";

let broken = false;
export const googleUsable = (): boolean => googleMapsKey() !== "" && !broken;
export const markGoogleBroken = () => {
  broken = true;
};

// Google calls window.gm_authFailure() when it refuses the key (wrong key, address not allowed,
// billing off). Fan it out to the maps on the page.
const listeners = new Set<() => void>();
(window as Window & { gm_authFailure?: () => void }).gm_authFailure = () => {
  markGoogleBroken();
  listeners.forEach((listener) => {
    listener();
  });
};

export function onGoogleAuthFailure(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}
