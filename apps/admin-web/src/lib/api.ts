import { createGeoApi, type GeoApi } from "@geo/api-client";

/** Same-origin by default: the gateway serves the app and proxies /api. */
const baseUrl = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? window.location.origin;

export const geo: GeoApi = createGeoApi({ baseUrl });
