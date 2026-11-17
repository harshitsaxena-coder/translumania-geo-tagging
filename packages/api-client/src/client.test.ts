import { describe, expect, it, vi } from "vitest";

import { createGeoApi, LOGIN_TIMEOUT_MS, unwrap } from "./client";
import { ApiError, errorMessage } from "./errors";

const BASE = "https://api.test";
const user = {
  id: "11111111-1111-1111-1111-111111111111",
  email: "a@example.com",
  full_name: "A",
  mobile: null,
  role: "ADMIN" as const,
  region: null,
  is_active: true,
  last_login_at: null,
  created_at: "2026-01-01T00:00:00Z",
};
const tokens = (n: number) => ({
  access_token: `access-${n}`,
  token_type: "bearer",
  expires_in: 900,
  user,
});
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

function urlOf(input: RequestInfo | URL): string {
  return input instanceof Request ? input.url : input.toString();
}

describe("session", () => {
  it("login stores the token in memory and sends it on later calls", async () => {
    const fetch = vi.fn<typeof globalThis.fetch>(async (input) => {
      if (urlOf(input).endsWith("/auth/login")) return json(tokens(1));
      return json(user);
    });
    const geo = createGeoApi({ baseUrl: BASE, fetch });

    await geo.session.login("a@example.com", "pw");
    expect(geo.session.get()).toEqual({ status: "signed-in", user });

    await geo.api.GET("/api/v1/auth/me");
    const sent = fetch.mock.calls.at(-1)![0] as Request;
    expect(sent.headers.get("authorization")).toBe("Bearer access-1");
  });

  it("login failure throws a typed ApiError and stays signed out", async () => {
    const fetch = vi.fn<typeof globalThis.fetch>(async () =>
      json(
        {
          error: {
            code: "invalid_credentials",
            message: "Invalid email or password",
            request_id: "r1",
          },
        },
        401,
      ),
    );
    const geo = createGeoApi({ baseUrl: BASE, fetch });
    const err = await geo.session.login("a@example.com", "bad").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).code).toBe("invalid_credentials");
    expect((err as ApiError).requestId).toBe("r1");
    expect(geo.session.get().status).toBe("unknown");
  });

  it("restore() signs out when there is no valid refresh cookie", async () => {
    const fetch = vi.fn<typeof globalThis.fetch>(async () =>
      json({ error: { code: "invalid_token" } }, 401),
    );
    const geo = createGeoApi({ baseUrl: BASE, fetch });
    expect(await geo.session.restore()).toEqual({ status: "signed-out" });
  });

  it("restore() reports offline (not signed out) when the server can't be reached", async () => {
    let online = false;
    const fetch = vi.fn<typeof globalThis.fetch>(async () => {
      if (!online) throw new TypeError("Failed to fetch");
      return json(tokens(1));
    });
    const geo = createGeoApi({ baseUrl: BASE, fetch });
    expect(await geo.session.restore()).toEqual({ status: "offline" });

    online = true; // connection back: retrying restores the session from the cookie
    expect(await geo.session.restore()).toEqual({ status: "signed-in", user });
  });

  it("a network failure never signs out an active session", async () => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockResolvedValueOnce(json(tokens(1)))
      .mockRejectedValueOnce(new TypeError("Failed to fetch"));
    const geo = createGeoApi({ baseUrl: BASE, fetch });
    await geo.session.restore();
    expect(await geo.session.restore()).toEqual({ status: "signed-in", user });
  });

  it("a rate-limited sign-in gives a clear message and can be retried at once", async () => {
    const limited = json(
      { error: { code: "rate_limited", message: "Too many attempts. Please wait a few seconds." } },
      429,
    );
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockResolvedValueOnce(limited)
      .mockResolvedValueOnce(json(tokens(1)));
    const geo = createGeoApi({ baseUrl: BASE, fetch });
    const err = await geo.session.login("a@example.com", "pw").catch((e: unknown) => e);
    expect((err as ApiError).code).toBe("rate_limited");
    expect(errorMessage(err)).toMatch(/Too many attempts/);
    await geo.session.login("a@example.com", "pw"); // nothing left pending from the 429
    expect(geo.session.get().status).toBe("signed-in");
  });

  it("a sign-in that never answers gives up with a clear message", async () => {
    vi.useFakeTimers();
    try {
      const fetch = vi.fn<typeof globalThis.fetch>(
        (_input, init) =>
          new Promise((_resolve, reject) => {
            init?.signal?.addEventListener("abort", () => {
              reject(init.signal?.reason as Error);
            });
          }),
      );
      const geo = createGeoApi({ baseUrl: BASE, fetch });
      const pending = geo.session.login("a@example.com", "pw").catch((e: unknown) => e);
      await vi.advanceTimersByTimeAsync(LOGIN_TIMEOUT_MS + 1);
      const err = await pending;
      expect(errorMessage(err)).toBe("The server didn't answer in time. Please try again.");
      expect(geo.session.get().status).toBe("unknown");
    } finally {
      vi.useRealTimers();
    }
  });

  it("a response whose body never finishes also gives up (the rate-limit hang)", async () => {
    vi.useFakeTimers();
    try {
      const stalled = () =>
        new Response(new ReadableStream({ start() {} }), {
          status: 429,
          headers: { "content-type": "application/json" },
        });
      const fetch = vi.fn<typeof globalThis.fetch>(async () => stalled());
      const geo = createGeoApi({ baseUrl: BASE, fetch });
      const pending = geo.session.login("a@example.com", "pw").catch((e: unknown) => e);
      await vi.advanceTimersByTimeAsync(LOGIN_TIMEOUT_MS + 1);
      expect(errorMessage(await pending)).toBe(
        "The server didn't answer in time. Please try again.",
      );
    } finally {
      vi.useRealTimers();
    }
  });

  it("login sends the keep-me-signed-in choice only when given", async () => {
    const bodies: unknown[] = [];
    const fetch = vi.fn<typeof globalThis.fetch>(async (_input, init) => {
      bodies.push(JSON.parse(init?.body as string));
      return json(tokens(1));
    });
    const geo = createGeoApi({ baseUrl: BASE, fetch });
    await geo.session.login("a@example.com", "pw", { remember: false });
    await geo.session.login("a@example.com", "pw");
    expect(bodies).toEqual([
      { email: "a@example.com", password: "pw", remember: false },
      { email: "a@example.com", password: "pw" },
    ]);
  });

  it("notifies subscribers on change", async () => {
    const geo = createGeoApi({ baseUrl: BASE, fetch: vi.fn(async () => json(tokens(1))) });
    const listener = vi.fn();
    const unsubscribe = geo.session.subscribe(listener);
    await geo.session.restore();
    expect(listener).toHaveBeenCalled();
    unsubscribe();
  });
});

describe("token refresh", () => {
  it("refreshes once for concurrent 401s and retries each request", async () => {
    let refreshCalls = 0;
    const fetch = vi.fn<typeof globalThis.fetch>(async (input) => {
      const url = urlOf(input);
      if (url.endsWith("/auth/login")) return json(tokens(1));
      if (url.endsWith("/auth/refresh")) {
        refreshCalls += 1;
        await new Promise((r) => setTimeout(r, 10));
        return json(tokens(2));
      }
      const auth = (input as Request).headers.get("authorization");
      return auth === "Bearer access-2"
        ? json({ items: [], total: 0, limit: 25, offset: 0 })
        : json({}, 401);
    });
    const geo = createGeoApi({ baseUrl: BASE, fetch });
    await geo.session.login("a@example.com", "pw");

    const results = await Promise.all([
      geo.api.GET("/api/v1/users"),
      geo.api.GET("/api/v1/users"),
      geo.api.GET("/api/v1/users"),
    ]);
    expect(refreshCalls).toBe(1);
    results.forEach((r) => {
      expect(r.response.status).toBe(200);
    });
  });

  it("replays the request body on retry", async () => {
    const bodies: string[] = [];
    const fetch = vi.fn<typeof globalThis.fetch>(async (input) => {
      const url = urlOf(input);
      if (url.endsWith("/auth/login")) return json(tokens(1));
      if (url.endsWith("/auth/refresh")) return json(tokens(2));
      const req = input as Request;
      bodies.push(await req.text());
      return req.headers.get("authorization") === "Bearer access-2"
        ? json(user, 201)
        : json({}, 401);
    });
    const geo = createGeoApi({ baseUrl: BASE, fetch });
    await geo.session.login("a@example.com", "pw");
    const res = await geo.api.POST("/api/v1/users", {
      body: { email: "b@example.com", full_name: "B", role: "ENGINEER", password: "Secret-pass-1" },
    });
    expect(res.response.status).toBe(201);
    expect(bodies).toHaveLength(2);
    expect(bodies[0]).toBe(bodies[1]);
  });

  it("signs out when refresh is rejected", async () => {
    const fetch = vi.fn<typeof globalThis.fetch>(async (input) => {
      const url = urlOf(input);
      if (url.endsWith("/auth/login")) return json(tokens(1));
      if (url.endsWith("/auth/refresh")) return json({ error: { code: "invalid_token" } }, 401);
      return json({}, 401);
    });
    const geo = createGeoApi({ baseUrl: BASE, fetch });
    await geo.session.login("a@example.com", "pw");
    const res = await geo.api.GET("/api/v1/auth/me");
    expect(res.response.status).toBe(401);
    expect(geo.session.get()).toEqual({ status: "signed-out" });
  });

  it("logout clears the session even if the network call fails", async () => {
    const fetch = vi.fn<typeof globalThis.fetch>(async (input) => {
      if (urlOf(input).endsWith("/auth/login")) return json(tokens(1));
      throw new TypeError("network down");
    });
    const geo = createGeoApi({ baseUrl: BASE, fetch });
    await geo.session.login("a@example.com", "pw");
    await expect(geo.session.logout()).rejects.toThrow("network down");
    expect(geo.session.get()).toEqual({ status: "signed-out" });
  });
});

function catchSync(fn: () => unknown): ApiError {
  try {
    fn();
  } catch (e) {
    return e as ApiError;
  }
  throw new Error("expected an error");
}

describe("unwrap and errors", () => {
  it("keeps the server message when openapi-fetch already consumed the body", async () => {
    const geo = createGeoApi({
      baseUrl: BASE,
      fetch: vi.fn(async () =>
        json(
          { error: { code: "email_taken", message: "A user with this email already exists" } },
          409,
        ),
      ),
    });
    const result = await geo.api.GET("/api/v1/users");
    expect(result.response.bodyUsed).toBe(true); // the scenario that broke the old implementation
    const err = catchSync(() => unwrap(result));
    expect(err.status).toBe(409);
    expect(err.code).toBe("email_taken");
    expect(err.message).toBe("A user with this email already exists");
  });

  it("returns data for 2xx and throws ApiError with field errors for 422", async () => {
    expect(unwrap({ data: { ok: 1 }, response: new Response(null, { status: 200 }) })).toEqual({
      ok: 1,
    });
    const body = {
      error: {
        code: "validation_error",
        message: "Request validation failed",
        details: [{ field: "email", message: "bad" }],
      },
    };
    const err = catchSync(() => unwrap({ error: body, response: json(body, 422) }));
    expect(err.message).toBe("Request validation failed");
    expect(err.fieldErrors()).toEqual({ email: "bad" });
  });

  it("produces friendly messages for gateway and network failures", async () => {
    const err = catchSync(() =>
      unwrap({ error: "<html>", response: new Response("<html>", { status: 502 }) }),
    );
    expect(err.message).toMatch(/server is having trouble/);
    expect(errorMessage(new TypeError("Failed to fetch"))).toMatch(/Cannot reach the server/);
  });
});
