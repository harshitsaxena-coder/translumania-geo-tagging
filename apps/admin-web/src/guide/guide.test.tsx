import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { adminUser, fakeServer, json, renderApp, sessionHandler } from "../test/harness";
import { toursFor } from "./tours";

function setup(user = adminUser) {
  const session = sessionHandler(user);
  return fakeServer((req) => {
    const path = new URL(req.url).pathname;
    if (path === "/api/v1/alerts/summary") return json({ open: 0, exceptions: 0 });
    if (path === "/api/v1/alerts") return json({ items: [], total: 0, limit: 25, offset: 0 });
    if (path === "/api/v1/users" || path === "/api/v1/tags" || path === "/api/v1/hospitals")
      return json({ items: [], total: 0, limit: 25, offset: 0 });
    return session(req);
  });
}

describe("guided tours", () => {
  it("shows the welcome tour once, on the first visit to the Overview", async () => {
    localStorage.setItem("geo.tours.auto", "on");
    const { geo } = setup();
    renderApp(geo, "/");
    expect(await screen.findByText("Your numbers at a glance")).toBeVisible();
    expect(screen.getByText("1 / 5")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("What needs attention")).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Close" }));
    await waitFor(() => {
      expect(screen.queryByText("What needs attention")).toBeNull();
    });
    expect(JSON.parse(localStorage.getItem(`geo.tours.seen.${adminUser.id}`) ?? "[]")).toEqual([
      "welcome",
    ]);
  });

  it("does not start by itself again, but can be replayed from Help, across pages", async () => {
    localStorage.setItem("geo.tours.auto", "on");
    localStorage.setItem(`geo.tours.seen.${adminUser.id}`, JSON.stringify(["welcome"]));
    const { geo } = setup();
    const router = renderApp(geo, "/");
    await screen.findByRole("button", { name: /Help/ });
    expect(screen.queryByText("Your numbers at a glance")).toBeNull();

    await userEvent.click(screen.getByRole("button", { name: /Help/ }));
    await userEvent.click(await screen.findByText("Set up the system"));
    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/users");
    });
    expect(await screen.findByText("1. Add your team")).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/tags");
    });
    expect(await screen.findByText("2. Create NFC tags")).toBeVisible();
  });

  it("lets a user switch automatic tours off", async () => {
    localStorage.setItem("geo.tours.auto", "on");
    localStorage.setItem(`geo.tours.seen.${adminUser.id}`, JSON.stringify(["welcome"]));
    const { geo } = setup();
    renderApp(geo, "/");
    await userEvent.click(await screen.findByRole("button", { name: /Help/ }));
    await userEvent.click(await screen.findByText("Show tours automatically"));
    expect(localStorage.getItem("geo.tours.auto")).toBe("off");
  });

  it("gives client viewers only the tours and steps they can use", () => {
    const viewer = toursFor("VIEWER");
    expect(viewer.map((t) => t.id)).toEqual(["welcome", "alerts"]);
    expect(viewer.find((t) => t.id === "alerts")!.steps.map((s) => s.title)).not.toContain(
      "Decide",
    );
    expect(toursFor("ADMIN").map((t) => t.id)).toEqual(["welcome", "alerts", "setup"]);
  });
});
