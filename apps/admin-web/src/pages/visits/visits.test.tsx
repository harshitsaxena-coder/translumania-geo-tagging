import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { adminUser, fakeServer, json, renderApp, sessionHandler } from "../../test/harness";
import type { OverviewStats, VisitRow } from "./queries";

const hospital = { id: "h1", name: "Ruby Hall Clinic", city: "Pune", region: "West" };
const visit: VisitRow = {
  id: "00000000-0000-0000-0000-0000000000d1",
  type: "VERIFICATION",
  created_at: new Date().toISOString(),
  status: "EXCEPTION",
  entry_method: "MANUAL",
  manual_reason: "Tag missing",
  console: { id: "00000000-0000-0000-0000-0000000000a1", serial_number: "53941", hospital },
  engineer: { id: "00000000-0000-0000-0000-000000000006", full_name: "Arjun Engineer" },
  lat: 18.538,
  lng: 73.8567,
  distance_m: 2000,
  gps_accuracy_m: 8,
  floor: "2",
  room: "Cath Lab 1",
  condition: "GOOD",
  problems: ["You are 2.0 km from where this console was registered (allowed 100 m)."],
  photos: [],
};
const stats: OverviewStats = {
  consoles: 4,
  by_status: { VERIFIED: 2, NEEDS_REVIEW: 1, EXCEPTION: 1 },
  verified_recently: 2,
  verified_recently_pct: 50,
  overdue: 1,
  overdue_after_days: 60,
  visits_7d: 3,
  visits_30d: 5,
  outcomes_30d: { VERIFIED: 3, EXCEPTION: 2 },
  without_tag_30d: 1,
  without_tag_pct_30d: 20,
  registrations_30d: 4,
  recent_visits: [visit],
};

function setup() {
  const session = sessionHandler(adminUser);
  return fakeServer((req) => {
    const url = new URL(req.url);
    switch (url.pathname) {
      case "/api/v1/visits":
        return json({ items: [visit], total: 1, limit: 25, offset: 0 });
      case "/api/v1/stats/engineers":
        return json([
          {
            engineer: visit.engineer,
            region: "West",
            visits: 5,
            verified: 3,
            needs_review: 0,
            exceptions: 2,
            without_tag: 1,
            last_visit_at: visit.created_at,
          },
        ]);
      case "/api/v1/stats/overview":
        return json(stats);
      case "/api/v1/assets/map":
        return json({
          items: [
            {
              id: visit.console!.id,
              serial_number: "53941",
              status: "EXCEPTION",
              lat: 18.52,
              lng: 73.85,
              overdue: false,
              open_alerts: 1,
              hospital_name: "Ruby Hall Clinic",
            },
          ],
          total: 1,
          truncated: false,
        });
      case "/api/v1/alerts/summary":
        return json({ open: 2, exceptions: 1 });
      case "/api/v1/alerts":
        return json({
          items: [
            {
              id: "00000000-0000-0000-0000-0000000000f1",
              type: "LOCATION_MISMATCH",
              severity: "EXCEPTION",
              status: "OPEN",
              title: "Location mismatch",
              message: visit.problems[0],
              created_at: visit.created_at,
              updated_at: visit.created_at,
              asset: {
                id: visit.console!.id,
                serial_number: "53941",
                status: "EXCEPTION",
                hospital,
              },
              subject_user: null,
              assignee: null,
              occurrences: 1,
            },
          ],
          total: 1,
          limit: 5,
          offset: 0,
        });
      case "/api/v1/tags":
      case "/api/v1/users":
        return json({ items: [], total: 3, limit: 1, offset: 0 });
      default:
        return session(req);
    }
  });
}

describe("visits", () => {
  it("lists visits with outcome, console link and filters", async () => {
    const { geo, requests } = setup();
    renderApp(geo, "/visits");
    const link = await screen.findByRole("link", { name: "53941" });
    const row = link.closest("tr")!;
    expect(row).toHaveTextContent("Exception");
    await userEvent.click(screen.getByLabelText("Filter by outcome"));
    await userEvent.click(await screen.findByTitle("Registrations"));
    await waitFor(() => {
      const last = requests.filter((r) => new URL(r.url).pathname === "/api/v1/visits").at(-1)!;
      expect(new URL(last.url).searchParams.get("type")).toBe("REGISTRATION");
    });
  });

  it("shows engineer activity and filters visits by engineer", async () => {
    const { geo, requests } = setup();
    const router = renderApp(geo, "/visits?tab=engineers");
    const name = await screen.findByRole("button", { name: "Arjun Engineer" });
    expect(name.closest("tr")).toHaveTextContent("5");
    await userEvent.click(name);
    await waitFor(() => {
      expect(router.state.location.search).toContain(`engineer=${visit.engineer!.id}`);
    });
    await waitFor(() => {
      expect(
        requests.some((r) => new URL(r.url).searchParams.get("user_id") === visit.engineer!.id),
      ).toBe(true);
    });
  });
});

describe("overview numbers", () => {
  it("shows console KPIs, status breakdown, what needs attention and recent visits", async () => {
    const { geo } = setup();
    renderApp(geo, "/");
    const consoles = await screen.findByRole("region", { name: "Consoles" });
    await waitFor(() => {
      expect(within(consoles).getByText("4")).toBeInTheDocument();
    });
    expect(
      within(screen.getByRole("region", { name: "Verified recently" })).getByText("50%"),
    ).toBeInTheDocument();
    const overdue = screen.getByRole("region", { name: "Overdue" });
    expect(within(overdue).getByRole("link", { name: "Overdue" })).toHaveAttribute(
      "href",
      "/consoles?overdue=true",
    );
    expect(screen.getByRole("img", { name: "Console status breakdown" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Verified\s*2/ })).toHaveAttribute(
      "href",
      "/consoles?status=VERIFIED",
    );
    expect(await screen.findByRole("link", { name: /Location mismatch/ })).toHaveAttribute(
      "href",
      "/alerts?alert=00000000-0000-0000-0000-0000000000f1",
    );
    expect(screen.getByText("1 console is overdue for a visit")).toBeInTheDocument();
    const map = await screen.findByRole("region", { name: "Map of consoles coloured by status" });
    expect(within(map).getByRole("listitem")).toHaveAttribute("data-tone", "danger");
    expect(screen.getAllByRole("link", { name: "53941" }).length).toBeGreaterThan(0);
  });
});
