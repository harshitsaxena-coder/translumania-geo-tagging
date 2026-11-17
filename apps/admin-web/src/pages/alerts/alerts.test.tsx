import type { User } from "@geo/api-client";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { adminUser, fakeServer, json, renderApp, sessionHandler } from "../../test/harness";
import type { Alert, AlertDetail } from "./queries";

const viewer = {
  ...adminUser,
  id: "00000000-0000-0000-0000-000000000005",
  role: "VIEWER" as const,
};
const asset = {
  id: "00000000-0000-0000-0000-0000000000a1",
  serial_number: "53941",
  status: "NEEDS_REVIEW" as const,
  hospital: { id: "00000000-0000-0000-0000-0000000000b1", name: "Ruby Hall Clinic", city: "Pune" },
};

function alert(id: string, extra: Partial<Alert> = {}): Alert {
  return {
    id: `00000000-0000-0000-0000-${id.padStart(12, "0")}`,
    type: "DATA_MISMATCH",
    severity: "REVIEW",
    status: "OPEN",
    title: "Details to confirm",
    message: "Floor changed from 2 to 3. An administrator will confirm the change.",
    created_at: "2026-11-07T09:00:00Z",
    updated_at: "2026-11-07T09:00:00Z",
    asset,
    subject_user: null,
    assignee: null,
    occurrences: 1,
    ...extra,
  };
}

const exceptionAlert = alert("2", {
  type: "LOCATION_MISMATCH",
  severity: "EXCEPTION",
  title: "Location mismatch",
  message: "You are 2.0 km from where this console was registered (allowed 100 m).",
  occurrences: 3,
});
const reviewAlert = alert("1");

function detail(base: Alert, extra: Partial<AlertDetail> = {}): AlertDetail {
  return {
    ...base,
    details: {},
    resolution_note: null,
    resolved_at: null,
    resolved_by: null,
    record: {
      floor: "2",
      room: "Cath Lab 1",
      exact_location: "Left of the door",
      baseline_lat: 18.52,
      baseline_lng: 73.85,
      geofence_radius_m: null,
      effective_radius_m: 100,
    },
    visit: {
      id: "00000000-0000-0000-0000-0000000000d1",
      type: "VERIFICATION",
      created_at: "2026-11-07T09:00:00Z",
      entry_method: "NFC",
      manual_reason: null,
      engineer: { id: "00000000-0000-0000-0000-000000000006", full_name: "Arjun Engineer" },
      lat: 18.52,
      lng: 73.85,
      gps_accuracy_m: 8,
      distance_m: 12,
      floor: "3",
      room: "Cath Lab 1",
      exact_location: "Left of the door",
      condition: "GOOD",
      observations: "Moved last month",
      results: [
        { rule: "geo_fence", result: "pass", message: "" },
        {
          rule: "location_change",
          result: "warn",
          message: "Floor changed from 2 to 3. An administrator will confirm the change.",
        },
      ],
      photos: [{ kind: "VISIT_PHOTO", url: "/geo-images/visit-photo/x.jpg?X-Amz-Expires=300" }],
    },
    actions: ["acknowledge", "assign", "accept_change", "resolve", "dismiss"],
    ...extra,
  };
}

function setup(user: User = adminUser, current: AlertDetail = detail(reviewAlert)) {
  const session = sessionHandler(user);
  const state = { detail: current };
  const server = fakeServer(async (req) => {
    const url = new URL(req.url);
    const path = url.pathname;
    if (path === "/api/v1/alerts/summary") return json({ open: 2, exceptions: 1 });
    if (path === "/api/v1/alerts")
      return json({ items: [exceptionAlert, reviewAlert], total: 2, limit: 25, offset: 0 });
    if (path === "/api/v1/users")
      return json({
        items: [
          { ...adminUser, id: "00000000-0000-0000-0000-000000000009", full_name: "Mira Admin" },
        ],
        total: 1,
        limit: 100,
        offset: 0,
      });
    const action = path.match(/^\/api\/v1\/alerts\/[^/]+\/(\w+)$/)?.[1];
    if (action && req.method === "POST") {
      const body = (await req
        .clone()
        .json()
        .catch(() => ({}))) as Record<string, unknown>;
      state.detail =
        action === "acknowledge"
          ? {
              ...state.detail,
              status: "ACKNOWLEDGED",
              actions: state.detail.actions.filter((a) => a !== "acknowledge"),
            }
          : action === "assign"
            ? {
                ...state.detail,
                assignee: { id: String(body.assignee_id), full_name: "Mira Admin" },
              }
            : {
                ...state.detail,
                status: action === "resolve" ? "RESOLVED" : "DISMISSED",
                resolution_note: String(body.note),
                resolved_at: "2026-11-07T10:00:00Z",
                resolved_by: { id: adminUser.id, full_name: adminUser.full_name },
                actions: [],
              };
      return json(state.detail);
    }
    if (path.startsWith("/api/v1/alerts/")) return json(state.detail);
    return session(req);
  });
  return server;
}

describe("alerts inbox", () => {
  it("lists alerts with severity, console and repeat count; badge in the sidebar", async () => {
    const { geo, requests } = setup();
    renderApp(geo, "/alerts");
    expect(await screen.findByRole("heading", { name: "Alerts" })).toBeInTheDocument();
    await screen.findByText("Location mismatch");
    const rows = screen.getAllByRole("row");
    expect(rows[1]).toHaveTextContent("Exception");
    expect(rows[1]).toHaveTextContent("Location mismatch");
    expect(rows[2]).toHaveTextContent("Needs review");
    expect(await screen.findByTitle("2 open alerts")).toBeInTheDocument();
    expect(requests.some((r) => new URL(r.url).searchParams.get("open_only") === "true")).toBe(
      true,
    );
  });

  it("filters by status, type and severity", async () => {
    const { geo, requests } = setup();
    renderApp(geo, "/alerts");
    await screen.findAllByRole("row");
    await userEvent.click(screen.getByLabelText("Filter by severity"));
    await userEvent.click(await screen.findByTitle("Exception"));
    await waitFor(() => {
      expect(
        requests.some((r) => new URL(r.url).searchParams.get("severity") === "EXCEPTION"),
      ).toBe(true);
    });
    await userEvent.click(screen.getByLabelText("Filter by status"));
    await userEvent.click(await screen.findByTitle("Resolved"));
    await waitFor(() => {
      const last = requests.filter((r) => new URL(r.url).pathname === "/api/v1/alerts").at(-1)!;
      expect(new URL(last.url).searchParams.get("status")).toBe("RESOLVED");
      expect(new URL(last.url).searchParams.get("open_only")).toBe("false");
    });
  });

  it("opens an alert from its link with the evidence side by side", async () => {
    const { geo } = setup();
    renderApp(geo, `/alerts?alert=${reviewAlert.id}`);
    const drawer = await screen.findByRole("dialog");
    expect(await within(drawer).findByText("Arjun Engineer", { exact: false })).toBeInTheDocument();
    const compare = within(drawer).getByRole("table", { name: "Record and visit" });
    const floor = within(compare).getByRole("row", { name: /Floor/ });
    expect(floor).toHaveClass("is-changed");
    expect(floor).toHaveTextContent("23 (changed)");
    expect(within(drawer).getByText("Moved last month")).toBeInTheDocument();
    const map = within(drawer).getByRole("region", {
      name: /recorded position and where the visit/,
    });
    expect(within(map).getByText("circle 100 m")).toBeInTheDocument();
    expect(
      within(map).getByRole("button", { name: "Where the visit was made" }),
    ).toBeInTheDocument();
    expect(within(drawer).getByAltText("Console photo")).toHaveAttribute(
      "src",
      "/geo-images/visit-photo/x.jpg?X-Amz-Expires=300",
    );
    expect(
      within(drawer).getByText("12 m from the recorded position", { exact: false }),
    ).toBeInTheDocument();
  });

  it("accepts a change with a required note", async () => {
    const { geo, requests } = setup();
    renderApp(geo, `/alerts?alert=${reviewAlert.id}`);
    const drawer = await screen.findByRole("dialog");
    await userEvent.click(await within(drawer).findByRole("button", { name: "Accept change" }));
    await screen.findByText("The floor and room from this visit become the console's record.");
    const modal = screen.getAllByRole("dialog").at(-1)!;
    const ok = within(modal).getByRole("button", { name: "Accept change" });
    expect(ok).toBeDisabled();
    await userEvent.type(within(modal).getByLabelText("Note"), "Moved upstairs");
    await userEvent.click(ok);
    await waitFor(() => {
      expect(within(drawer).getAllByText("Resolved").length).toBe(2); // status + resolution row
    });
    expect(within(drawer).getByText(/Moved upstairs/)).toBeInTheDocument();
    const call = requests.find((r) => r.url.endsWith("/resolve"))!;
    expect(await call.json()).toEqual({ note: "Moved upstairs", action: "accept_change" });
    expect(within(drawer).queryByRole("region", { name: "Actions" })).not.toBeInTheDocument();
  });

  it("acknowledges and assigns", async () => {
    const { geo, requests } = setup();
    renderApp(geo, `/alerts?alert=${reviewAlert.id}`);
    const drawer = await screen.findByRole("dialog");
    await userEvent.click(await within(drawer).findByRole("button", { name: "Acknowledge" }));
    await waitFor(() => {
      expect(within(drawer).queryByRole("button", { name: "Acknowledge" })).not.toBeInTheDocument();
    });
    await userEvent.click(within(drawer).getByLabelText("Assign to"));
    await userEvent.click(await screen.findByTitle("Mira Admin"));
    await waitFor(() => {
      expect(requests.some((r) => r.url.endsWith("/assign"))).toBe(true);
    });
  });

  it("is read-only for viewers", async () => {
    const { geo } = setup(viewer, detail(reviewAlert, { actions: [] }));
    renderApp(geo, `/alerts?alert=${reviewAlert.id}`);
    const drawer = await screen.findByRole("dialog");
    await within(drawer).findByText("Checks");
    expect(within(drawer).queryByRole("region", { name: "Actions" })).not.toBeInTheDocument();
  });
});
