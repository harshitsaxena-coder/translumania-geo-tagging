/**
 * Typed API client with session handling.
 *
 * - Access token: memory only (never localStorage), so XSS can't harvest a stored token.
 * - Refresh token: httpOnly cookie managed by the browser; JS never sees it.
 * - On a 401 the client refreshes once (single-flight, shared by all concurrent requests)
 *   and retries the original request once. If refresh fails, the session ends.
 */
import createClient, { type Client } from "openapi-fetch";

import { ApiError, apiErrorFromBody, toApiError } from "./errors";
import type { components, paths } from "./schema";

export type User = components["schemas"]["UserOut"];
export type TokenResponse = components["schemas"]["TokenResponse"];

/**
 * - unknown: app just started, session not checked yet
 * - offline: the server couldn't be reached while checking, so we don't know yet. The refresh
 *   cookie may still be valid: show a "no connection" screen and call restore() again, never
 *   send the user to the login page for this.
 */
export type SessionState =
  | { status: "unknown" }
  | { status: "offline" }
  | { status: "signed-out" }
  | { status: "signed-in"; user: User };

export interface LoginOptions {
  /** "Keep me signed in on this device" (server default: true). */
  remember?: boolean;
}

type RefreshResult = "ok" | "rejected" | "network-error";

export interface ApiClientOptions {
  baseUrl: string;
  /** Injected for tests; defaults to the global fetch. */
  fetch?: typeof fetch;
}

const AUTH_PATH = "/api/v1/auth/";
/** Password hashing takes well under a second; 20 s means the server or network is stuck. */
export const LOGIN_TIMEOUT_MS = 20_000;
/** Cookie-authenticated endpoints: a 401 here must never trigger a refresh loop. */
const SESSION_ENDPOINTS = new Set(["login", "refresh", "logout"].map((p) => `${AUTH_PATH}${p}`));

export interface GeoApi {
  api: Client<paths>;
  session: {
    get: () => SessionState;
    subscribe: (listener: () => void) => () => void;
    /** Restore a session from the refresh cookie (on app start, and to retry when offline). */
    restore: () => Promise<SessionState>;
    login: (email: string, password: string, options?: LoginOptions) => Promise<User>;
    logout: () => Promise<void>;
    setUser: (user: User) => void;
  };
}

export function createGeoApi({
  baseUrl,
  fetch: baseFetch = globalThis.fetch.bind(globalThis),
}: ApiClientOptions): GeoApi {
  let accessToken: string | null = null;
  let state: SessionState = { status: "unknown" };
  let refreshInFlight: Promise<RefreshResult> | null = null;
  const listeners = new Set<() => void>();

  const setState = (next: SessionState) => {
    state = next;
    listeners.forEach((l) => {
      l();
    });
  };

  const applyTokens = (body: TokenResponse) => {
    accessToken = body.access_token;
    setState({ status: "signed-in", user: body.user });
  };

  const signOutLocally = () => {
    accessToken = null;
    setState({ status: "signed-out" });
  };

  const authCall = async (path: string): Promise<Response> =>
    baseFetch(`${baseUrl}${AUTH_PATH}${path}`, { method: "POST", credentials: "include" });

  const refresh = (): Promise<RefreshResult> => {
    refreshInFlight ??= (async (): Promise<RefreshResult> => {
      try {
        const res = await authCall("refresh");
        if (!res.ok) {
          signOutLocally();
          return "rejected";
        }
        applyTokens((await res.json()) as TokenResponse);
        return "ok";
      } catch {
        // Network failure: keep the current state; the caller sees the original error.
        return "network-error";
      } finally {
        refreshInFlight = null;
      }
    })();
    return refreshInFlight;
  };

  const withAuth = (request: Request): Request => {
    const headers = new Headers(request.headers);
    if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
    return new Request(request, { headers });
  };

  const authFetch = async (input: Request): Promise<Response> => {
    const retryCopy = input.clone(); // body streams can be read only once
    const response = await baseFetch(withAuth(input));
    const isSessionEndpoint = SESSION_ENDPOINTS.has(new URL(input.url).pathname);
    if (response.status !== 401 || isSessionEndpoint || state.status !== "signed-in")
      return response;
    return (await refresh()) === "ok" ? baseFetch(withAuth(retryCopy)) : response;
  };

  const api = createClient<paths>({ baseUrl, fetch: authFetch, credentials: "include" });

  return {
    api,
    session: {
      get: () => state,
      subscribe(listener) {
        listeners.add(listener);
        return () => listeners.delete(listener);
      },
      async restore() {
        const result = await refresh();
        // Rejected: refresh() already signed out. Unreachable server: the cookie may still be
        // valid, so report "offline" instead of sending the user to the login page.
        if (result === "network-error" && state.status !== "signed-in") {
          setState({ status: "offline" });
        }
        return state;
      },
      async login(email, password, options = {}) {
        // A sign-in that never answers must not leave the button spinning (E14-5). The limit
        // covers reading the body too: a response whose body stalls is as stuck as no response.
        const controller = new AbortController();
        const timer = setTimeout(() => {
          controller.abort(new DOMException("Sign-in timed out", "TimeoutError"));
        }, LOGIN_TIMEOUT_MS);
        let body: TokenResponse;
        try {
          const res = await baseFetch(`${baseUrl}${AUTH_PATH}login`, {
            method: "POST",
            credentials: "include",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ email, password, ...options }),
            signal: controller.signal,
          });
          if (!res.ok) throw await withDeadline(toApiError(res), controller.signal);
          body = (await withDeadline(res.json(), controller.signal)) as TokenResponse;
        } finally {
          clearTimeout(timer);
        }
        applyTokens(body);
        return body.user;
      },
      async logout() {
        try {
          await authCall("logout");
        } finally {
          signOutLocally();
        }
      },
      setUser(user) {
        if (state.status === "signed-in") setState({ status: "signed-in", user });
      },
    },
  };
}

/** Rejects with the signal's reason when it aborts, even if the work itself never settles. */
function withDeadline<T>(work: Promise<T>, signal: AbortSignal): Promise<T> {
  if (signal.aborted) return Promise.reject(signal.reason as Error);
  return new Promise<T>((resolve, reject) => {
    const onAbort = () => {
      reject(signal.reason as Error);
    };
    signal.addEventListener("abort", onAbort, { once: true });
    work.then(resolve, reject).finally(() => {
      signal.removeEventListener("abort", onAbort);
    });
  });
}

/** Unwrap an openapi-fetch result: return data or throw a typed ApiError. */
export function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  if (result.response.ok) return result.data as T; // undefined for 204 No Content
  // openapi-fetch has already parsed (and consumed) the error body into `result.error`.
  throw apiErrorFromBody(result.response, result.error);
}

export { ApiError };
