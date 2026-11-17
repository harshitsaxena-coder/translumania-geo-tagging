import type { User } from "@geo/api-client";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { adminUser, fakeServer, json, renderApp, sessionHandler } from "../../test/harness";
import type { ConsoleDetail, ConsoleRow, VisitRow } from "./queries";

const viewer = {
  ...adminUser,
  id: "00000000-0000-0000-0000-000000000005",
  role: "VIEWER" as const,
};
const hospital = {
  id: "00000000-0000-0000-0000-0000000000b1",
  name: "Ruby Hall Clinic",
  city: "Pune",
  region: "West",
};
const CONSOLE_ID = "00000000-0000-0000-0000-0000000000a1";

const row: ConsoleRow = {
  id: CONSOLE_ID,
  serial_number: "53941",
  ref_number: "825Dx",
  model: null,
  status: "NEEDS_REVIEW",
  hospital,
  floor: "2",
  room: "Cath Lab 1",
  last_visit_at: "2026-11-07T09:00:00Z",
  last_verified_at: null,
  open_alerts: 2,
  overdue: true,
  tag_code: "TG-0042",
};

const detail: ConsoleDetail = {
  ...row,
  mfg_date: "2024-08-01",
  exact_location: "Left of the door",
  condition: "GOOD",
  baseline_lat: 18.5204,
  baseline_lng: 73.8567,
  geofence_radius_m: null,
  effective_radius_m: 100,
  registered_at: "2026-11-01T09:00:00Z",
  registered_by: { id: "00000000-0000-0000-0000-000000000007", full_name: "Priya Sales" },
  created_at: "2026-11-01T09:00:00Z",
  updated_at: "2026-11-07T09:00:00Z",
  tags: [{ id: "00000000-0000-0000-0000-0000000000c1", code: "TG-0042", status: "ACTIVE" }],
  visits_total: 1,
  extra: [{ key: "power_backup", label: "UPS connected", value: true }],
};

const visit: VisitRow = {
  id: "00000000-0000-0000-0000-0000000000d1",
  type: "VERIFICATION",
  created_at: "2026-11-07T09:00:00Z",
  status: "NEEDS_REVIEW",
  entry_method: "NFC",
  manual_reason: null,
  console: { id: CONSOLE_ID, serial_number: "53941", hospital },
  engineer: { id: "00000000-0000-0000-0000-000000000006", full_name: "Arjun Engineer" },
  lat: 18.5205,
  lng: 73.8567,
  distance_m: 12,
  gps_accuracy_m: 8,
  floor: "3",
  room: "Cath Lab 1",
  condition: "GOOD",
  problems: ["Floor changed from 2 to 3. An administrator will confirm the change."],
  photos: [{ kind: "VISIT_PHOTO", url: "/geo-images/visit-photo/x.jpg?X-Amz-Expires=300" }],
};

const NEW_TAG = "00000000-0000-0000-0000-0000000000c9";

function setup(user: User = adminUser, opts: { untagged?: boolean } = {}) {
  const session = sessionHandler(user);
  const state = { detail: opts.untagged ? { ...detail, tag_code: null, tags: [] } : detail };
  return fakeServer(async (req) => {
    const url = new URL(req.url);
    const path = url.pathname;
    if (path === "/api/v1/assets") return json({ items: [row], total: 1, limit: 25, offset: 0 });
    if (path === "/api/v1/assets/map")
      return json({
        items: [
          {
            id: CONSOLE_ID,
            serial_number: "53941",
            status: "NEEDS_REVIEW",
            lat: 18.52,
            lng: 73.85,
            overdue: true,
            open_alerts: 2,
            hospital_name: "Ruby Hall Clinic",
          },
        ],
        total: 1,
        truncated: false,
      });
    if (path === `/api/v1/assets/${CONSOLE_ID}/visits`)
      return json({ items: [visit], total: 1, limit: 10, offset: 0 });
    if (path === `/api/v1/assets/${CONSOLE_ID}/audit`)
      return json({
        items: [
          {
            id: 7,
            action: "asset.updated",
            created_at: "2026-11-07T10:00:00Z",
            actor: { id: adminUser.id, full_name: adminUser.full_name },
            before: { floor: "2" },
            after: { floor: "3", via: "alert" },
          },
        ],
        total: 1,
        limit: 10,
        offset: 0,
      });
    if (path === "/api/v1/hospitals")
      return json({
        items: [
          {
            ...hospital,
            status: "ACTIVE",
            lat: null,
            lng: null,
            state: null,
            address: null,
            distance_m: null,
          },
        ],
        total: 1,
        limit: 20,
        offset: 0,
      });
    if (path === `/api/v1/assets/${CONSOLE_ID}` && req.method === "PATCH") {
      const body = (await req.clone().json()) as Record<string, unknown>;
      state.detail = { ...state.detail, floor: String(body.floor) };
      return json(state.detail);
    }
    if (path === `/api/v1/assets/${CONSOLE_ID}/retire`) {
      state.detail = { ...state.detail, status: "RETIRED", open_alerts: 0 };
      return json(state.detail);
    }
    if (path === `/api/v1/assets/${CONSOLE_ID}`) return json(state.detail);
    const unassigned = {
      id: NEW_TAG,
      code: "TG-0050",
      status: "UNASSIGNED",
      asset: null,
      assigned_at: null,
      revoked_at: null,
      revoke_reason: null,
      replaced_by_id: null,
      created_at: "2026-11-01T09:00:00Z",
    };
    if (path === "/api/v1/tags")
      return json({ items: [unassigned], total: 1, limit: 20, offset: 0 });
    if (path === `/api/v1/tags/${NEW_TAG}/assign`) {
      state.detail = {
        ...state.detail,
        tag_code: "TG-0050",
        tags: [{ id: NEW_TAG, code: "TG-0050", status: "ACTIVE" }],
      };
      return json({ ...unassigned, status: "ACTIVE" });
    }
    if (path === "/api/v1/alerts/summary") return json({ open: 0, exceptions: 0 });
    if (path === "/api/v1/exports/consoles.csv")
      return new URL(req.url).searchParams.get("status") === "RETIRED"
        ? json(
            {
              error: {
                code: "export_too_large",
                message: "120,000 rows match; exports are limited to 100,000. Narrow the filters.",
              },
            },
            422,
          )
        : new Response("\ufeffSerial,Status\r\n53941,Needs review\r\n", {
            headers: {
              "content-type": "text/csv; charset=utf-8",
              "content-disposition": 'attachment; filename="consoles-2026-11-09.csv"',
              "x-export-rows": "1",
            },
          });
    return session(req);
  });
}

describe("consoles", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("downloads the filtered consoles as CSV, and explains a refused export", async () => {
    const created = vi.fn<(blob: Blob) => string>(() => "blob:consoles");
    Object.assign(URL, { createObjectURL: created, revokeObjectURL: vi.fn() });
    const clicked: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      clicked.push(this.download);
    });
    const { geo, requests } = setup();
    renderApp(geo, "/consoles?status=NEEDS_REVIEW&sort=-alerts");
    await screen.findByRole("link", { name: "53941" });
    await userEvent.click(screen.getByRole("button", { name: /Download CSV/ }));
    expect(await screen.findByText("Downloaded 1 row")).toBeInTheDocument();
    expect(clicked).toEqual(["consoles-2026-11-09.csv"]);
    expect(await created.mock.calls[0]![0].text()).toContain("53941,Needs review");
    const call = requests.find((r) => new URL(r.url).pathname === "/api/v1/exports/consoles.csv")!;
    const params = new URL(call.url).searchParams;
    expect(params.get("status")).toBe("NEEDS_REVIEW");
    expect(params.get("sort")).toBe("-alerts");
    expect(params.has("limit") || params.has("offset")).toBe(false); // every matching row
    expect(call.headers.get("Authorization")).toBe("Bearer t"); // never a token in the link

    const { geo: geo2 } = setup();
    renderApp(geo2, "/consoles?status=RETIRED");
    await screen.findAllByRole("link", { name: "53941" });
    const buttons = screen.getAllByRole("button", { name: /Download CSV/ });
    await userEvent.click(buttons.at(-1)!);
    expect(await screen.findByText(/exports are limited to 100,000/)).toBeInTheDocument();
  });

  it("switches to a map of the filtered consoles and opens one from it", async () => {
    const { geo, requests } = setup();
    const router = renderApp(geo, "/consoles?status=NEEDS_REVIEW");
    await screen.findByRole("link", { name: "53941" });
    await userEvent.click(screen.getByText("Map"));
    await waitFor(() => {
      expect(router.state.location.search).toContain("view=map");
    });
    const map = await screen.findByRole("region", {
      name: "Map of the consoles matching the filters",
    });
    expect(screen.getByText("1 console with a recorded position.")).toBeInTheDocument();
    const call = requests.find((r) => new URL(r.url).pathname === "/api/v1/assets/map")!;
    expect(new URL(call.url).searchParams.get("status")).toBe("NEEDS_REVIEW");
    expect(within(map).getByRole("listitem")).toHaveAttribute("data-tone", "warning");
    await userEvent.click(within(map).getByRole("button", { name: "53941" }));
    await waitFor(() => {
      expect(router.state.location.pathname).toBe(`/consoles/${CONSOLE_ID}`);
    });
  });

  it("lists consoles with status, overdue and alert count; filters go into the URL", async () => {
    const { geo, requests } = setup();
    const router = renderApp(geo, "/consoles");
    expect(await screen.findByRole("heading", { name: "Consoles" })).toBeInTheDocument();
    // The sidebar highlights the current section.
    expect(screen.getByRole("menuitem", { name: /Consoles/ })).toHaveClass(
      "ant-menu-item-selected",
    );
    const link = await screen.findByRole("link", { name: "53941" });
    expect(link).toHaveAttribute("href", `/consoles/${CONSOLE_ID}`);
    const rowEl = link.closest("tr")!;
    expect(rowEl).toHaveTextContent("Needs review");
    expect(rowEl).toHaveTextContent("Ruby Hall Clinic");

    await userEvent.click(screen.getByLabelText("Filter by last visit"));
    await userEvent.click(await screen.findByTitle("Overdue only"));
    await waitFor(() => {
      expect(router.state.location.search).toContain("overdue=true");
    });
    expect(requests.some((r) => new URL(r.url).searchParams.get("overdue") === "true")).toBe(true);
  });

  it("opens with filters from a shared link", async () => {
    const { geo, requests } = setup();
    renderApp(geo, "/consoles?status=EXCEPTION&sort=-alerts");
    await screen.findByRole("link", { name: "53941" });
    const call = requests.find((r) => new URL(r.url).pathname === "/api/v1/assets")!;
    const params = new URL(call.url).searchParams;
    expect(params.get("status")).toBe("EXCEPTION");
    expect(params.get("sort")).toBe("-alerts");
  });

  it("shows the console with its history and audit trail", async () => {
    const { geo } = setup();
    renderApp(geo, `/consoles/${CONSOLE_ID}`);
    expect(await screen.findByRole("heading", { name: "53941" })).toBeInTheDocument();
    expect(screen.getByText("Ruby Hall Clinic, Pune")).toBeInTheDocument();
    expect(screen.getByText("100 m (default)")).toBeInTheDocument();
    expect(screen.getByText("UPS connected")).toBeInTheDocument(); // extra question (E12-15)
    const map = await screen.findByRole("region", { name: /Map of console 53941/ });
    expect(within(map).getByText("circle 100 m")).toBeInTheDocument();
    expect(within(map).getByRole("button", { name: "Recorded position" })).toBeInTheDocument();
    expect(within(map).getByRole("button", { name: /^Visit / })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "2 open alerts" })).toHaveAttribute(
      "href",
      "/alerts?q=53941",
    );
    const history = await screen.findByRole("list", { name: "Visits" });
    expect(within(history).getByText(/Floor changed from 2 to 3/)).toBeInTheDocument();
    expect(within(history).getByText(/Arjun Engineer/)).toBeInTheDocument();
    expect(within(history).getByAltText("Console photo")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("tab", { name: "Audit trail" }));
    expect(await screen.findByText("Record changed")).toBeInTheDocument();
    expect(screen.getByText("floor: 2 → 3")).toBeInTheDocument();
  });

  it("lets an admin correct the record", async () => {
    const { geo, requests } = setup();
    renderApp(geo, `/consoles/${CONSOLE_ID}`);
    await userEvent.click(await screen.findByRole("button", { name: /Edit details/ }));
    const floor = await screen.findByLabelText("Floor");
    await userEvent.clear(floor);
    await userEvent.type(floor, "4");
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => {
      expect(requests.some((r) => r.method === "PATCH")).toBe(true);
    });
    const patch = requests.find((r) => r.method === "PATCH")!;
    expect(await patch.json()).toEqual({
      floor: "4",
      room: "Cath Lab 1",
      exact_location: "Left of the door",
      geofence_radius_m: null,
    });
  });

  it("retires a console only with a reason", async () => {
    const { geo, requests } = setup();
    renderApp(geo, `/consoles/${CONSOLE_ID}`);
    await userEvent.click(await screen.findByRole("button", { name: /Retire/ }));
    await screen.findByText(/Retired consoles leave the active registry/);
    const confirm = screen.getByRole("button", { name: "Retire console" });
    expect(confirm).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Reason"), "Returned to manufacturer");
    await userEvent.click(confirm);
    await waitFor(() => {
      expect(screen.getAllByText("Retired").length).toBeGreaterThan(0);
    });
    const call = requests.find((r) => r.url.endsWith("/retire"))!;
    expect(await call.json()).toEqual({ reason: "Returned to manufacturer" });
    expect(screen.queryByRole("button", { name: /Edit details/ })).not.toBeInTheDocument();
  });

  it("is read-only for client viewers", async () => {
    const { geo } = setup(viewer);
    renderApp(geo, `/consoles/${CONSOLE_ID}`);
    await screen.findByRole("heading", { name: "53941" });
    expect(screen.queryByRole("button", { name: /Edit details/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Retire/ })).not.toBeInTheDocument();
  });

  it("filters consoles waiting for a tag", async () => {
    const { geo, requests } = setup();
    const router = renderApp(geo, "/consoles");
    await screen.findByRole("link", { name: "53941" });
    await userEvent.click(screen.getByLabelText("Filter by tag"));
    await userEvent.click(await screen.findByTitle("Waiting for a tag"));
    await waitFor(() => {
      expect(router.state.location.search).toContain("tagged=false");
    });
    expect(requests.some((r) => new URL(r.url).searchParams.get("tagged") === "false")).toBe(true);
  });

  it("fits a tag to a console registered without one", async () => {
    const { geo, requests } = setup(adminUser, { untagged: true });
    renderApp(geo, `/consoles/${CONSOLE_ID}`);
    expect(await screen.findByText("This console has no tag")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Fit a tag" }));
    const dialog = await screen.findByRole("dialog", { name: "Fit a tag to 53941" });
    await userEvent.click(within(dialog).getByRole("combobox"));
    await userEvent.click(await screen.findByTitle("TG-0050"));
    await userEvent.click(within(dialog).getByRole("button", { name: "Fit tag" }));
    await waitFor(() => {
      expect(screen.queryByText("This console has no tag")).not.toBeInTheDocument();
    });
    const call = requests.find((r) => r.url.endsWith(`/tags/${NEW_TAG}/assign`))!;
    expect(await call.json()).toEqual({ asset_id: CONSOLE_ID });
  });

  it("shows viewers that a tag is missing, without the action", async () => {
    const { geo } = setup(viewer, { untagged: true });
    renderApp(geo, `/consoles/${CONSOLE_ID}`);
    expect(await screen.findByText("This console has no tag")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Fit a tag" })).not.toBeInTheDocument();
  });
});
