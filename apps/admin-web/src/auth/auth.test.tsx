import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";
import { describe, expect, it, vi } from "vitest";

import { RouteError } from "../pages/RouteError";

import { adminUser, fakeServer, json, renderApp, sessionHandler } from "../test/harness";

describe("authentication flow", () => {
  it("redirects a signed-out visitor to login and returns them after signing in", async () => {
    const { geo, requests } = fakeServer((req) => {
      if (new URL(req.url).pathname === "/api/v1/auth/login") {
        return json({ access_token: "t", token_type: "bearer", expires_in: 900, user: adminUser });
      }
      if (new URL(req.url).pathname === "/api/v1/users")
        return json({ items: [], total: 0, limit: 25, offset: 0 });
      return sessionHandler(null)(req);
    });
    const router = renderApp(geo, "/users");

    const email = await screen.findByLabelText("Email");
    await userEvent.type(email, "admin@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "Correct-horse-42");
    await userEvent.click(screen.getByRole("button", { name: /sign in/i }));

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/users");
    });
    const login = requests.find((r) => r.url.endsWith("/auth/login"))!;
    expect(await login.json()).toEqual({
      email: "admin@example.com",
      password: "Correct-horse-42",
    });
  });

  it("shows the server's message on bad credentials", async () => {
    const { geo } = fakeServer((req) =>
      new URL(req.url).pathname === "/api/v1/auth/login"
        ? json(
            { error: { code: "invalid_credentials", message: "Invalid email or password" } },
            401,
          )
        : sessionHandler(null)(req),
    );
    renderApp(geo, "/login");
    await userEvent.type(await screen.findByLabelText("Email"), "admin@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "wrong-pass");
    await userEvent.click(screen.getByRole("button", { name: /sign in/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid email or password");
  });

  it("validates the form before calling the server", async () => {
    const { geo, requests } = fakeServer(sessionHandler(null));
    renderApp(geo, "/login");
    await userEvent.click(await screen.findByRole("button", { name: /sign in/i }));
    expect(await screen.findByText("Enter a valid email address")).toBeInTheDocument();
    expect(requests.some((r) => r.url.endsWith("/auth/login"))).toBe(false);
  });

  it("ignores open-redirect attempts after login", async () => {
    const { geo } = fakeServer((req) =>
      new URL(req.url).pathname === "/api/v1/auth/login"
        ? json({ access_token: "t", token_type: "bearer", expires_in: 900, user: adminUser })
        : sessionHandler(null)(req),
    );
    const router = renderApp(geo, "/login");
    await router.navigate("/login", { state: { from: "//evil.example.com" } });
    await userEvent.type(await screen.findByLabelText("Email"), "admin@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "Correct-horse-42");
    await userEvent.click(screen.getByRole("button", { name: /sign in/i }));
    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/");
    });
  });

  it("tells field staff to use the field app", async () => {
    const { geo } = fakeServer(sessionHandler({ ...adminUser, role: "ENGINEER" as never }));
    renderApp(geo, "/");
    expect(await screen.findByText("This account uses the field app")).toBeInTheDocument();
  });

  it("hides user management from client viewers", async () => {
    const { geo } = fakeServer(sessionHandler({ ...adminUser, role: "VIEWER" as never }));
    renderApp(geo, "/users");
    expect(await screen.findByText("No access")).toBeInTheDocument();
    expect(screen.queryByRole("menuitem", { name: /users/i })).not.toBeInTheDocument();
  });
});

describe("offline and errors", () => {
  it("shows a connection problem instead of the login page, then recovers", async () => {
    let offline = true;
    const handler = sessionHandler(adminUser);
    const { geo } = fakeServer((req) => {
      if (offline) throw new TypeError("Failed to fetch");
      return handler(req);
    });
    const router = renderApp(geo, "/users");
    expect(await screen.findByText("Can't reach the server")).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/users");

    offline = false;
    window.dispatchEvent(new Event("online"));
    await waitFor(() => {
      expect(geo.session.get().status).toBe("signed-in");
    });
  });

  it("replaces the router's developer error page", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    const Broken = () => {
      throw new Error("boom");
    };
    const router = createMemoryRouter(
      [{ errorElement: <RouteError />, children: [{ path: "/", element: <Broken /> }] }],
      { initialEntries: ["/"] },
    );
    render(<RouterProvider router={router} />);
    expect(await screen.findByText("Something went wrong")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reload" })).toBeInTheDocument();
  });
});
