import type { GeoApi, SessionState } from "@geo/api-client";
import { use, useSyncExternalStore } from "react";

import { ApiContext } from "./context";

export function useGeo(): GeoApi {
  const geo = use(ApiContext);
  if (!geo) throw new Error("useGeo must be used inside <ApiProvider>");
  return geo;
}

/** Current session; re-renders on sign-in, sign-out and token refresh. */
export function useSession(): SessionState {
  const { session } = useGeo();
  return useSyncExternalStore(session.subscribe, session.get);
}
