/** Fallback console lookup (E10): the server's label reading, the phone's barcode, the nearby list. */
import { unwrap, type components, type GeoApi } from "@geo/api-client";

export type Console = components["schemas"]["ConsoleOut"];
export type Identified = components["schemas"]["IdentifyOut"];

export async function identifyByLabel(geo: GeoApi, imageId: string): Promise<Identified> {
  return unwrap(await geo.api.POST("/api/v1/consoles/identify", { body: { image_id: imageId } }));
}

export async function consoleBySerial(geo: GeoApi, serial: string): Promise<Console> {
  return unwrap(
    await geo.api.GET("/api/v1/consoles/by-serial/{serial}", { params: { path: { serial } } }),
  );
}

export async function nearbyConsoles(
  geo: GeoApi,
  lat: number,
  lng: number,
  signal?: AbortSignal,
): Promise<Console[]> {
  const out = unwrap(
    await geo.api.GET("/api/v1/consoles/nearby", { params: { query: { lat, lng } }, signal }),
  );
  return out.items;
}

/** Consoles without a tag near the user (registered without one, E10-6), to fit a new tag. */
export async function untaggedConsoles(
  geo: GeoApi,
  lat: number,
  lng: number,
  signal?: AbortSignal,
): Promise<Console[]> {
  const out = unwrap(
    await geo.api.GET("/api/v1/consoles/untagged", { params: { query: { lat, lng } }, signal }),
  );
  return out.items;
}

export const REASONS = ["Tag damaged", "Tag missing", "Label unreadable"] as const;

export function distanceText(metres: number | null | undefined): string {
  if (metres == null) return "";
  return metres >= 1000 ? `${(metres / 1000).toFixed(1)} km` : `${Math.round(metres)} m`;
}
