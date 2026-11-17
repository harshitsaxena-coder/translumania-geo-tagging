import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { adminUser, fakeServer, json, renderApp, sessionHandler } from "../../test/harness";
import type { CheckResult, Hospital } from "./queries";

const ruby: Hospital = {
  id: "00000000-0000-0000-0000-0000000000b1",
  name: "Ruby Hall Clinic",
  city: "Pune",
  state: "Maharashtra",
  pincode: "411001",
  address: "40 Sassoon Road",
  lat: 18.5312,
  lng: 73.8772,
  region: "West",
  status: "ACTIVE",
};
const pending: Hospital = {
  ...ruby,
  id: "00000000-0000-0000-0000-0000000000b2",
  name: "City Care Hospital",
  address: null,
  lat: null,
  lng: null,
  status: "PENDING_REVIEW",
};

const checked: CheckResult = {
  ignored_columns: ["Beds"],
  counts: { new: 2, update: 0, unchanged: 0, error: 1 },
  rows: [
    {
      line: 2,
      action: "new",
      errors: [],
      row: {
        line: 2,
        name: "Sahyadri Hospital",
        city: "Pune",
        state: null,
        pincode: null,
        address: "Karve Road",
        region: null,
        lat: null,
        lng: null,
      },
      raw: { name: "Sahyadri Hospital", city: "Pune" },
      hospital_id: null,
      changes: [],
      has_position: false,
    },
    {
      line: 3,
      action: "new",
      errors: [],
      row: {
        line: 3,
        name: "Nowhere Clinic",
        city: "Pune",
        state: null,
        pincode: null,
        address: null,
        region: null,
        lat: null,
        lng: null,
      },
      raw: { name: "Nowhere Clinic", city: "Pune" },
      hospital_id: null,
      changes: [],
      has_position: false,
    },
    {
      line: 4,
      action: "error",
      errors: ["pincode: should be 6 digits"],
      row: null,
      raw: { name: "Bad Pin", city: "Pune", pincode: "41" },
      hospital_id: null,
      changes: [],
      has_position: false,
    },
  ],
};

function setup({ geocoderDown = false } = {}) {
  const session = sessionHandler(adminUser);
  const bodies: Record<string, unknown[]> = {};
  const server = fakeServer(async (req) => {
    const path = new URL(req.url).pathname;
    if (req.method !== "GET" && !path.startsWith("/api/v1/auth/"))
      (bodies[path] ??= []).push(await req.clone().json());
    if (path === "/api/v1/hospitals" && req.method === "GET")
      return json({ items: [ruby, pending], total: 2, limit: 25, offset: 0 });
    if (path === `/api/v1/hospitals/${pending.id}`) return json({ ...pending, status: "ACTIVE" });
    if (path === `/api/v1/hospitals/${ruby.id}`) return json(ruby);
    if (path === "/api/v1/hospitals/import/check") return json(checked);
    if (path === "/api/v1/hospitals/geocode") {
      if (geocoderDown)
        return json(
          { error: { code: "geocoder_unavailable", message: "Address lookup is unavailable." } },
          503,
        );
      const { query } = (await req.clone().json()) as { query: string };
      return json(
        query.startsWith("Sahyadri")
          ? {
              found: true,
              lat: 18.5089,
              lng: 73.8286,
              display_name: "Sahyadri Hospital, Karve Road, Pune",
              cached: false,
            }
          : { found: false, lat: null, lng: null, display_name: null, cached: false },
      );
    }
    if (path === "/api/v1/hospitals/import") return json({ created: 2, updated: 0, unchanged: 0 });
    if (path === "/api/v1/alerts/summary") return json({ open: 0, exceptions: 0 });
    return session(req);
  });
  return { ...server, bodies };
}

async function uploadFile() {
  const input = document.querySelector<HTMLInputElement>('input[type="file"]')!;
  await userEvent.upload(
    input,
    new File(["name,city\r\nSahyadri Hospital,Pune\r\n"], "hospitals.csv", { type: "text/csv" }),
  );
}

describe("hospitals", () => {
  it("lists hospitals, approves a pending one and edits another", async () => {
    const { geo, bodies } = setup();
    renderApp(geo, "/hospitals");
    const row = (await screen.findByText("City Care Hospital")).closest("tr")!;
    expect(row).toHaveTextContent("Pending review");
    expect(row).toHaveTextContent("Missing");
    await userEvent.click(within(row).getByRole("button", { name: "Approve" }));
    expect(await screen.findByText("City Care Hospital approved")).toBeVisible();
    expect(bodies[`/api/v1/hospitals/${pending.id}`]).toEqual([{ status: "ACTIVE" }]);

    await userEvent.click(screen.getByRole("button", { name: "Edit Ruby Hall Clinic" }));
    const drawer = await screen.findByRole("dialog");
    const pin = within(drawer).getByLabelText("PIN code");
    await userEvent.clear(pin);
    await userEvent.type(pin, "411002");
    await userEvent.click(within(drawer).getByRole("button", { name: "Save changes" }));
    await waitFor(() => {
      expect(bodies[`/api/v1/hospitals/${ruby.id}`]).toEqual([
        expect.objectContaining({ pincode: "411002", lat: 18.5312, lng: 73.8772 }),
      ]);
    });
  });

  it("shows hospitals on the map", async () => {
    const { geo } = setup();
    renderApp(geo, "/hospitals?view=map");
    expect(await screen.findByText("1 hospital with a position.")).toBeInTheDocument();
    const map = screen.getByRole("region", { name: "Map of hospitals" });
    expect(within(map).getAllByRole("listitem")).toHaveLength(1); // only the one with a position
  });

  it("imports a file: check, find positions, review and import", async () => {
    const { geo, bodies } = setup();
    renderApp(geo, "/hospitals/import");
    await screen.findByRole("heading", { name: "Import hospitals" });
    await uploadFile();

    expect(await screen.findByText("2 new")).toBeVisible();
    expect(screen.getByText("Columns not used: Beds.")).toBeVisible();
    expect(screen.getByText("pincode: should be 6 digits")).toBeVisible();
    expect(bodies["/api/v1/hospitals/import/check"]).toEqual([
      { csv: "name,city\r\nSahyadri Hospital,Pune\r\n" },
    ]);

    await userEvent.click(screen.getByRole("button", { name: "Find positions (2)" }));
    expect(await screen.findByText("Found: Sahyadri Hospital, Karve Road, Pune")).toBeVisible();
    expect(await screen.findByText(/Not found: type it/)).toBeVisible();
    expect(bodies["/api/v1/hospitals/geocode"]).toEqual([
      { query: "Sahyadri Hospital, Karve Road, Pune" },
      { query: "Nowhere Clinic, Pune" },
    ]);
    const map = screen.getByRole("region", { name: "Map of the hospitals in the file" });
    expect(within(map).getAllByRole("listitem")).toHaveLength(1);

    // Type the missing position by hand.
    await userEvent.type(screen.getByLabelText("Latitude, line 3"), "18.52");
    await userEvent.type(screen.getByLabelText("Longitude, line 3"), "73.85");
    await userEvent.click(screen.getByRole("button", { name: "Import 2 hospitals" }));
    expect(await screen.findByText("Hospitals imported")).toBeVisible();
    expect(screen.getByText("2 added, 0 updated, 0 already up to date.")).toBeVisible();
    const [sent] = bodies["/api/v1/hospitals/import"] as [{ rows: Record<string, unknown>[] }];
    expect(sent.rows.map((r) => [r.line, r.lat, r.lng])).toEqual([
      [2, 18.5089, 73.8286],
      [3, 18.52, 73.85],
    ]);
  });

  it("keeps going without the address lookup, and skips rows on request", async () => {
    const { geo, bodies } = setup({ geocoderDown: true });
    renderApp(geo, "/hospitals/import");
    await screen.findByRole("heading", { name: "Import hospitals" });
    await uploadFile();
    await userEvent.click(await screen.findByRole("button", { name: "Find positions (2)" }));
    expect(await screen.findByText(/Address lookup is unavailable/)).toBeVisible();
    await userEvent.click(screen.getByLabelText("Skip line 3"));
    await userEvent.click(screen.getByRole("button", { name: "Import 1 hospital" }));
    await screen.findByText("Hospitals imported");
    const [sent] = bodies["/api/v1/hospitals/import"] as [{ rows: Record<string, unknown>[] }];
    expect(sent.rows).toHaveLength(1);
    expect(sent.rows[0]).toMatchObject({ line: 2, lat: null, lng: null });
  });
});
