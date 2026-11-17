import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import {
  adminUser,
  fakeServer,
  json,
  renderApp,
  sessionHandler,
  type Handler,
} from "../../test/harness";

const engineer = {
  ...adminUser,
  id: "00000000-0000-0000-0000-000000000002",
  email: "ravi@example.com",
  full_name: "Ravi Kumar",
  role: "ENGINEER" as const,
  region: "North",
  last_login_at: "2026-11-05T09:00:00Z",
};

function usersServer(extra?: Handler) {
  return fakeServer(async (req) => {
    const url = new URL(req.url);
    const custom = await extra?.(req);
    if (custom) return custom;
    if (url.pathname === "/api/v1/users" && req.method === "GET") {
      const role = url.searchParams.get("role");
      const items = [adminUser, engineer].filter((u) => !role || u.role === role);
      return json({ items, total: items.length, limit: 25, offset: 0 });
    }
    return sessionHandler(adminUser)(req);
  });
}

describe("Users page", () => {
  it("lists users with role and status", async () => {
    const { geo } = usersServer();
    renderApp(geo, "/users");
    const row = (await screen.findByText("Ravi Kumar")).closest("tr")!;
    expect(within(row).getByText("Service engineer")).toBeInTheDocument();
    expect(within(row).getByText("Active")).toBeInTheDocument();
    expect(screen.getByText("2 users")).toBeInTheDocument();
  });

  it("sends role filter to the server", async () => {
    const { geo, requests } = usersServer();
    renderApp(geo, "/users");
    await screen.findByText("Ravi Kumar");
    await userEvent.click(screen.getByLabelText("Filter by role"));
    await userEvent.click(await screen.findByTitle("Service engineer"));
    await waitFor(() => {
      expect(requests.some((r) => new URL(r.url).searchParams.get("role") === "ENGINEER")).toBe(
        true,
      );
    });
  });

  it("debounces search so typing sends a single request", async () => {
    const { geo, requests } = usersServer();
    renderApp(geo, "/users");
    await screen.findByText("Ravi Kumar");
    await userEvent.type(screen.getByLabelText("Search users"), "ravi");
    await waitFor(() => {
      expect(requests.some((r) => new URL(r.url).searchParams.get("q") === "ravi")).toBe(true);
    });
    const searches = requests.filter((r) => new URL(r.url).searchParams.has("q"));
    expect(searches).toHaveLength(1);
  });

  it("creates a user and maps server validation errors onto fields", async () => {
    let attempts = 0;
    const { geo, requests } = usersServer((req) => {
      if (new URL(req.url).pathname === "/api/v1/users" && req.method === "POST") {
        attempts += 1;
        return attempts === 1
          ? json(
              { error: { code: "email_taken", message: "A user with this email already exists" } },
              409,
            )
          : json({ ...engineer, id: "new" }, 201);
      }
      return undefined;
    });
    renderApp(geo, "/users");
    await userEvent.click(await screen.findByRole("button", { name: /new user/i }));

    const drawer = await screen.findByRole("dialog");
    await userEvent.type(within(drawer).getByLabelText("Email"), "ravi@example.com");
    await userEvent.type(within(drawer).getByLabelText("Full name"), "Ravi Kumar");
    await userEvent.click(within(drawer).getByLabelText("Role"));
    await userEvent.click(await screen.findByTitle("Service engineer"));
    await userEvent.type(within(drawer).getByLabelText("Initial password"), "Field-work-2026");
    await userEvent.click(within(drawer).getByRole("button", { name: /create user/i }));

    expect(
      await within(drawer).findByText("A user with this email already exists"),
    ).toBeInTheDocument();

    await userEvent.click(within(drawer).getByRole("button", { name: /create user/i }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    const post = requests
      .filter((r) => r.method === "POST" && r.url.endsWith("/api/v1/users"))
      .at(-1)!;
    expect(await post.json()).toEqual({
      email: "ravi@example.com",
      full_name: "Ravi Kumar",
      role: "ENGINEER",
      mobile: null,
      region: null,
      password: "Field-work-2026",
    });
  });

  it("blocks weak passwords client-side", async () => {
    const { geo, requests } = usersServer();
    renderApp(geo, "/users");
    await userEvent.click(await screen.findByRole("button", { name: /new user/i }));
    const drawer = await screen.findByRole("dialog");
    await userEvent.type(within(drawer).getByLabelText("Initial password"), "short");
    await userEvent.click(within(drawer).getByRole("button", { name: /create user/i }));
    expect(await within(drawer).findByText("10-128 characters")).toBeInTheDocument();
    expect(requests.some((r) => r.method === "POST" && r.url.endsWith("/api/v1/users"))).toBe(
      false,
    );
  });

  it("deactivates a user after confirmation", async () => {
    const { geo, requests } = usersServer((req) =>
      req.method === "PATCH" ? json({ ...engineer, is_active: false }) : undefined,
    );
    renderApp(geo, "/users");
    await userEvent.click(await screen.findByRole("button", { name: "Actions for Ravi Kumar" }));
    await userEvent.click(await screen.findByText("Deactivate"));
    const confirm = await screen.findByRole("dialog");
    await userEvent.click(within(confirm).getByRole("button", { name: "Deactivate" }));
    await waitFor(() => {
      expect(requests.some((r) => r.method === "PATCH")).toBe(true);
    });
    const patch = requests.find((r) => r.method === "PATCH")!;
    expect(new URL(patch.url).pathname).toBe(`/api/v1/users/${engineer.id}`);
    expect(await patch.json()).toEqual({ is_active: false });
  });

  it("does not let an admin deactivate themselves", async () => {
    const { geo } = usersServer();
    renderApp(geo, "/users");
    await userEvent.click(await screen.findByRole("button", { name: "Actions for Asha Admin" }));
    const item = (await screen.findByText("Deactivate")).closest("li")!;
    expect(item).toHaveAttribute("aria-disabled", "true");
  });
});
