import { createGeoApi, type GeoApi, type User } from "@geo/api-client";
import { QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { App as AntApp, ConfigProvider } from "antd";
import { Suspense } from "react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { vi } from "vitest";

import { makeQueryClient } from "../lib/queryClient";
import { routes } from "../routes";
import { ApiProvider } from "@geo/react-session";

export const BASE = "http://localhost";

export const adminUser = {
  id: "00000000-0000-0000-0000-000000000001",
  email: "admin@example.com",
  full_name: "Asha Admin",
  mobile: null,
  role: "ADMIN" as const,
  region: null,
  is_active: true,
  last_login_at: null,
  created_at: "2026-01-01T00:00:00Z",
};

export function json(body: unknown, status = 200): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

export type Handler = (req: Request) => Response | undefined | Promise<Response | undefined>;

/** A real GeoApi client wired to an in-memory fake server. */
export function fakeServer(handler: Handler) {
  const requests: Request[] = [];
  const fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : new Request(input, init);
    requests.push(req.clone());
    const res = await handler(req);
    return res ?? json({ error: { code: "not_found", message: "Not found" } }, 404);
  });
  const geo = createGeoApi({ baseUrl: BASE, fetch });
  return { geo, requests, fetch };
}

export function sessionHandler(user: User | null): Handler {
  return (req) => {
    const path = new URL(req.url).pathname;
    if (path === "/api/v1/auth/refresh") {
      return user
        ? json({ access_token: "t", token_type: "bearer", expires_in: 900, user })
        : json({ error: { code: "invalid_token", message: "Session expired" } }, 401);
    }
    if (path === "/api/v1/auth/logout") return json(null, 204);
    return undefined;
  };
}

export function renderApp(geo: GeoApi, path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  void geo.session.restore();
  render(
    <ConfigProvider>
      <AntApp>
        <ApiProvider value={geo}>
          <QueryClientProvider client={makeQueryClient()}>
            <Suspense fallback={<div>loading</div>}>
              <RouterProvider router={router} />
            </Suspense>
          </QueryClientProvider>
        </ApiProvider>
      </AntApp>
    </ConfigProvider>,
  );
  return router;
}
