import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { User } from "@geo/api-client";
import { describe, expect, it } from "vitest";

import { adminUser, fakeServer, json, renderApp, sessionHandler } from "../test/harness";

const viewer = {
  ...adminUser,
  id: "00000000-0000-0000-0000-000000000005",
  role: "VIEWER" as const,
};
const TAG_TOTALS: Record<string, number> = { ACTIVE: 12, UNASSIGNED: 30, REVOKED: 2 };
const USER_TOTALS: Record<string, number> = { SALES: 4, ENGINEER: 9 };

function server(user: User) {
  const session = sessionHandler(user);
  return fakeServer((req) => {
    const url = new URL(req.url);
    if (url.pathname === "/api/v1/tags") {
      const total = TAG_TOTALS[url.searchParams.get("status") ?? ""] ?? 0;
      return json({ items: [], total, limit: 1, offset: 0 });
    }
    if (url.pathname === "/api/v1/users") {
      const total = USER_TOTALS[url.searchParams.get("role") ?? ""] ?? 0;
      return json({ items: [], total, limit: 1, offset: 0 });
    }
    return session(req);
  });
}

const kpi = (name: string) => screen.findByRole("region", { name });

describe("overview", () => {
  it("shows live tag and field-staff counts to an administrator", async () => {
    const { geo, requests } = server(adminUser);
    const router = renderApp(geo, "/");
    expect(await screen.findByRole("heading", { name: "Overview" })).toBeInTheDocument();

    await waitFor(async () => {
      expect(within(await kpi("Tags on consoles")).getByText("12")).toBeInTheDocument();
    });
    expect(within(await kpi("Tags ready to use")).getByText("30")).toBeInTheDocument();
    expect(within(await kpi("Revoked tags")).getByText("2")).toBeInTheDocument();
    const staff = await kpi("Field staff");
    await waitFor(() => {
      expect(within(staff).getByText("13")).toBeInTheDocument();
    });
    expect(within(staff).getByText("4 sales · 9 engineers")).toBeInTheDocument();
    // Only active accounts are counted.
    expect(requests.some((r) => new URL(r.url).searchParams.get("active") === "true")).toBe(true);
    // The old, wrong "no assets registered" message is gone.
    expect(screen.queryByText(/No assets registered yet/)).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /Create tags/ }));
    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/tags");
    });
  });

  it("shows a viewer the tag counts only and never asks for user data", async () => {
    const { geo, requests } = server(viewer);
    renderApp(geo, "/");
    await waitFor(async () => {
      expect(within(await kpi("Tags on consoles")).getByText("12")).toBeInTheDocument();
    });
    expect(screen.queryByRole("region", { name: "Field staff" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Create tags/ })).not.toBeInTheDocument();
    expect(requests.some((r) => new URL(r.url).pathname === "/api/v1/users")).toBe(false);
  });
});
