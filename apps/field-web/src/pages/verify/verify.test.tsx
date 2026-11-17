import "fake-indexeddb/auto";

import { createGeoApi } from "@geo/api-client";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Suspense } from "react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiProvider } from "@geo/react-session";

import { routes } from "../../routes";
import { changes, draftKey, newVerifyState, sameText, visitBody, type Asset } from "./model";

// The camera and the upload have their own tests; here they stand in so the flow can run.
vi.mock("../../capture/CameraCapture", () => ({
  CameraCapture: ({
    onCapture,
    captureLabel = "Take photo",
  }: {
    onCapture: (p: unknown) => void;
    captureLabel?: string;
  }) => (
    <button
      type="button"
      onClick={() => {
        onCapture({
          blob: new Blob(["jpeg"], { type: "image/jpeg" }),
          width: 1204,
          height: 1600,
          capturedAt: "2026-11-07T09:00:00Z",
          blurScore: 250,
        });
      }}
    >
      {captureLabel}
    </button>
  ),
}));
let photoWarnings: string[] = [];
vi.mock("@geo/api-client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@geo/api-client")>();
  return {
    ...actual,
    uploadPhoto: vi.fn((_geo: unknown, _blob: Blob, { kind }: { kind: string }) =>
      Promise.resolve({
        id: "00000000-0000-0000-0000-00000000bbbb",
        key: "k",
        kind,
        size_bytes: 4,
        width: 1204,
        height: 1600,
        blur_score: 250,
        brightness: 130,
        checks: { blur_ok: true, brightness_ok: true, duplicate: null },
        warnings: photoWarnings,
      }),
    ),
  };
});

const TOKEN = "AbCdEfGhIjKlMnOpQrStUv";
const engineer = {
  id: "00000000-0000-0000-0000-000000000006",
  email: "arjun@example.com",
  full_name: "Arjun Engineer",
  mobile: null,
  role: "ENGINEER" as const,
  region: "West",
  is_active: true,
  last_login_at: null,
  created_at: "2026-01-01T00:00:00Z",
};
const asset: Asset = {
  id: "00000000-0000-0000-0000-0000000000e1",
  serial_number: "53941",
  ref_number: "825Dx",
  model: null,
  status: "PENDING_VERIFICATION",
  hospital: {
    id: "00000000-0000-0000-0000-0000000000b1",
    name: "Ruby Hall Clinic",
    city: "Pune",
    status: "ACTIVE",
  },
  floor: "2",
  room: "Cath Lab 1",
  exact_location: "Left of the door",
  condition: "GOOD",
  last_verified_at: null,
} as Asset;

const pass = (rule: string) => ({ rule, result: "pass", message: "" });
const visit = (
  outcome: string,
  extra: { rule: string; result: string; message: string }[] = [],
) => ({
  visit_id: "00000000-0000-0000-0000-0000000000d2",
  outcome,
  distance_m: outcome === "EXCEPTION" ? 2000 : 12.4,
  results: [pass("gps_accuracy"), ...extra],
  asset: {
    id: asset.id,
    serial_number: "53941",
    status: outcome,
    last_verified_at: null,
  },
  tag_code: "TG-0042",
});
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

interface Options {
  nextAction?: string;
  visitResponses?: (Response | Error)[];
}

function setup(opts: Options = {}) {
  const sent: { path: string; body: unknown }[] = [];
  const visitResponses = opts.visitResponses ?? [];
  const fetch = vi.fn<typeof globalThis.fetch>(async (input) => {
    const req = input instanceof Request ? input : new Request(input);
    const path = new URL(req.url).pathname;
    const body: unknown =
      req.method === "POST"
        ? await req
            .clone()
            .json()
            .catch(() => null)
        : null;
    sent.push({ path, body });
    if (path.endsWith("/auth/refresh"))
      return json({ access_token: "t", token_type: "bearer", expires_in: 900, user: engineer });
    if (path === "/api/v1/tags/resolve") {
      const nextAction = opts.nextAction ?? "verify";
      return json({
        tag: { id: "00000000-0000-0000-0000-0000000000c1", code: "TG-0042", status: "ACTIVE" },
        asset,
        next_action: nextAction,
        outcome: nextAction === "verify" ? "ready_to_verify" : "view_only",
        message: "This console is registered. Only engineers verify consoles.",
      });
    }
    if (path === "/api/v1/visits") {
      const next = visitResponses.shift();
      if (next instanceof Error) throw next;
      return next ?? json(visit("VERIFIED"), 201);
    }
    return json({}, 404);
  });
  const geo = createGeoApi({ baseUrl: "http://localhost", fetch });
  void geo.session.restore();
  const view = () => {
    const router = createMemoryRouter(routes, { initialEntries: [`/t/${TOKEN}/verify`] });
    return render(
      <ApiProvider value={geo}>
        <Suspense fallback={<div>loading</div>}>
          <RouterProvider router={router} />
        </Suspense>
      </ApiProvider>,
    );
  };
  const visits = () =>
    sent.filter((s) => s.path === "/api/v1/visits").map((s) => s.body as Record<string, unknown>);
  return { view, visits };
}

let gpsMode: "ok" | "denied" = "ok";

beforeEach(async () => {
  gpsMode = "ok";
  photoWarnings = [];
  Object.defineProperty(window, "isSecureContext", { value: true, configurable: true });
  Object.defineProperty(navigator, "geolocation", {
    configurable: true,
    value: {
      watchPosition: (success: PositionCallback, failure: PositionErrorCallback) => {
        setTimeout(() => {
          if (gpsMode === "denied")
            failure({ code: 1, PERMISSION_DENIED: 1 } as GeolocationPositionError);
          else
            success({
              coords: { latitude: 18.5204, longitude: 73.8567, accuracy: 9 },
              timestamp: Date.now(),
            } as GeolocationPosition);
        }, 0);
        return 1;
      },
      clearWatch: () => undefined,
    },
  });
  const { purgeOldDrafts } = await import("../../capture/drafts");
  await purgeOldDrafts(new Date(Date.now() + 365 * 24 * 3600 * 1000));
});

afterEach(() => {
  vi.clearAllMocks();
});

async function toDetails() {
  await userEvent.click(await screen.findByRole("button", { name: "Take console photo" }));
  return screen.findByRole("heading", { name: "Check details" });
}

async function toReview(edit?: () => Promise<void>) {
  await toDetails();
  await edit?.();
  await userEvent.click(screen.getByLabelText("Good"));
  await userEvent.click(screen.getByRole("button", { name: "Continue" }));
  await screen.findByRole("heading", { name: "Review" });
  return screen.findByRole("button", { name: "Submit verification" });
}

async function submit() {
  const button = await screen.findByRole("button", { name: "Submit verification" });
  await waitFor(() => {
    expect(button).toBeEnabled(); // waits for the GPS fix
  });
  await userEvent.click(button);
}

describe("verification", () => {
  it("walks an engineer from the photo to a verified console", async () => {
    const { view, visits } = setup();
    view();
    expect(await screen.findByText(/53941 · Ruby Hall Clinic/)).toBeInTheDocument();
    await toDetails();
    // Pre-filled from the console's record; nothing marked as changed.
    expect(screen.getByLabelText(/^Floor/)).toHaveValue("2");
    expect(screen.getByLabelText(/^Room/)).toHaveValue("Cath Lab 1");
    expect(screen.getByLabelText(/^Exact location/)).toHaveValue("Left of the door");
    expect(document.querySelector(".was")).toBeNull(); // no field marked as changed
    expect(screen.getByText(/last time: Good/)).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("Good"));
    await userEvent.type(screen.getByLabelText(/Observations/), "All fine");
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    await screen.findByRole("heading", { name: "Review" });
    expect(screen.queryByRole("region", { name: "Changes" })).not.toBeInTheDocument();
    await submit();

    expect(await screen.findByRole("heading", { name: "Verified" })).toBeInTheDocument();
    expect(screen.getByText(/where it should be/)).toBeInTheDocument();
    expect(screen.getByText("12 m from the recorded position")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Reasons" })).not.toBeInTheDocument();
    const [body] = visits();
    expect(body).toMatchObject({
      tag_token: TOKEN,
      photo_image_id: "00000000-0000-0000-0000-00000000bbbb",
      floor: "2",
      room: "Cath Lab 1",
      exact_location: "Left of the door",
      condition: "GOOD",
      observations: "All fine",
      lat: 18.5204,
      lng: 73.8567,
      gps_accuracy_m: 9,
    });
    expect(body?.submission_id).toMatch(/^[0-9a-f-]{36}$/);
  });

  it("marks changes and shows why the visit needs review", async () => {
    const reason = "Floor changed from 2 to 3. An administrator will confirm the change.";
    const { view, visits } = setup({
      visitResponses: [
        json(
          visit("NEEDS_REVIEW", [{ rule: "location_change", result: "warn", message: reason }]),
          201,
        ),
      ],
    });
    view();
    await toReview(async () => {
      const floor = screen.getByLabelText(/^Floor/);
      await userEvent.clear(floor);
      await userEvent.type(floor, "3");
      expect(screen.getByText("· was: 2")).toBeInTheDocument();
      expect(floor).toHaveClass("changed");
      expect(screen.getByLabelText(/^Room/)).not.toHaveClass("changed");
      expect(screen.getByText(/administrator will confirm it/)).toBeInTheDocument();
    });
    const changed = screen.getByRole("region", { name: "Changes" });
    expect(within(changed).getByText("Floor: 2 → 3")).toBeInTheDocument();
    await submit();

    expect(await screen.findByRole("heading", { name: "Needs review" })).toBeInTheDocument();
    const reasons = screen.getByRole("region", { name: "Reasons" });
    expect(within(reasons).getByText("To review")).toBeInTheDocument();
    expect(within(reasons).getByText(reason)).toBeInTheDocument();
    expect(visits()[0]).toMatchObject({ floor: "3" });
  });

  it("explains an exception in plain language", async () => {
    const reason = "You are 2.0 km from where this console was registered (allowed 100 m).";
    const { view } = setup({
      visitResponses: [
        json(visit("EXCEPTION", [{ rule: "geo_fence", result: "fail", message: reason }]), 201),
      ],
    });
    view();
    await toReview();
    await submit();
    expect(await screen.findByRole("heading", { name: "Exception" })).toBeInTheDocument();
    expect(screen.getByText("What doesn't match")).toBeInTheDocument();
    expect(screen.getByText(reason)).toBeInTheDocument();
    expect(screen.getByText("2.0 km from the recorded position")).toBeInTheDocument();
  });

  it("asks for today's condition before moving on", async () => {
    const { view } = setup();
    view();
    await toDetails();
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Choose the console's condition today.");
    expect(screen.getByRole("heading", { name: "Check details" })).toBeInTheDocument();
  });

  it("keeps a photo with warnings on screen until the engineer decides", async () => {
    photoWarnings = ["The photo looks blurry. Retake it if you can."];
    const { view } = setup();
    view();
    await userEvent.click(await screen.findByRole("button", { name: "Take console photo" }));
    expect(await screen.findByText(/looks blurry/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Retake" }));
    expect(await screen.findByRole("button", { name: "Take console photo" })).toBeInTheDocument();
  });

  it("retries with the same submission ID and resumes from the saved draft", async () => {
    const { view, visits } = setup({ visitResponses: [new TypeError("Failed to fetch")] });
    const first = view();
    await toReview();
    await submit();
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Review" })).toBeInTheDocument();

    // The phone was closed: reopening the tag resumes at the review with the same answers.
    first.unmount();
    view();
    expect(await screen.findByRole("heading", { name: "Review" })).toBeInTheDocument();
    await submit();
    expect(await screen.findByRole("heading", { name: "Verified" })).toBeInTheDocument();
    const [a, b] = visits();
    expect(b?.submission_id).toBe(a?.submission_id);
  });

  it("asks for a new photo when the uploaded one is gone", async () => {
    const { view } = setup({
      visitResponses: [
        json({ error: { code: "image_in_use", message: "This image is already in use" } }, 409),
      ],
    });
    view();
    await toReview();
    await submit();
    expect(await screen.findByRole("heading", { name: "Console photo" })).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Please take it again");
    expect(screen.getByRole("button", { name: "Take console photo" })).toBeInTheDocument();
  });

  it("needs a GPS fix to submit", async () => {
    gpsMode = "denied";
    const { view } = setup();
    view();
    const button = await toReview();
    expect(button).toBeDisabled();
    expect(screen.getByText(/needs your location/)).toBeInTheDocument();
  });

  it("refuses a tag this user can't verify", async () => {
    const { view } = setup({ nextAction: "none" });
    view();
    expect(
      await screen.findByRole("heading", { name: "Can't verify this tag" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent(/Only engineers verify/);
  });
});

describe("verification model", () => {
  it("compares like the server and lists changes", () => {
    expect(sameText(" Cath  lab 1 ", "cath lab 1")).toBe(true);
    const state = newVerifyState("TG-0042", asset);
    expect(state.details.condition).toBe(""); // chosen again on every visit
    expect(changes(state)).toEqual([]);
    state.details = { ...state.details, room: "", condition: "DAMAGED" };
    expect(changes(state)).toEqual([
      { field: "room", label: "Room", was: "Cath Lab 1", now: "—" },
      { field: "condition", label: "Condition", was: "Good", now: "Damaged" },
    ]);
  });

  it("builds the request only when the photo and condition are there", () => {
    const fix = { lat: 1, lng: 2, accuracy: 3, capturedAt: "2026-11-07T10:00:00Z" };
    const state = newVerifyState("TG-0042", { ...asset, floor: null, condition: null });
    const nfc = { method: "NFC", token: TOKEN, tagCode: "TG-0042" } as const;
    expect(visitBody(state, nfc, fix)).toBeNull();
    state.details.condition = "GOOD";
    state.photo = { image: { id: "img" } as never };
    expect(visitBody(state, nfc, fix, new Date("2026-11-07T10:00:00Z"))).toMatchObject({
      entry_method: "NFC",
      tag_token: TOKEN,
      floor: null,
      photo_image_id: "img",
      captured_at: "2026-11-07T10:00:00.000Z",
    });
  });

  it("sends the right identification for each method, never the tag token otherwise", () => {
    const fix = { lat: 1, lng: 2, accuracy: 3, capturedAt: "2026-11-07T10:00:00Z" };
    const state = newVerifyState("53941", asset);
    state.details.condition = "GOOD";
    state.photo = { image: { id: "img" } as never };
    const label = visitBody(
      state,
      { method: "LABEL_SCAN", assetId: "a1", labelImageId: "l1" },
      fix,
    );
    expect(label).toMatchObject({
      entry_method: "LABEL_SCAN",
      asset_id: "a1",
      label_image_id: "l1",
    });
    expect(label).not.toHaveProperty("tag_token");
    const manual = visitBody(
      state,
      { method: "MANUAL", assetId: "a1", reason: "Tag missing" },
      fix,
    );
    expect(manual).toMatchObject({
      entry_method: "MANUAL",
      asset_id: "a1",
      manual_reason: "Tag missing",
    });
    expect(draftKey({ method: "MANUAL", assetId: "a1", reason: "x" })).toBe("verify:asset:a1");
    expect(draftKey({ method: "NFC", token: TOKEN, tagCode: "TG-0042" })).toBe("verify:TG-0042");
  });
});
