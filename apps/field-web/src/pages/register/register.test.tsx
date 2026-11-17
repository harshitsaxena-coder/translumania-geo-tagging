import "fake-indexeddb/auto";

import { createGeoApi } from "@geo/api-client";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Suspense } from "react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiProvider } from "@geo/react-session";

import { routes } from "../../routes";

// The camera and the upload have their own tests; here they stand in so the flow can run.
vi.mock("../../capture/CameraCapture", () => ({
  CameraCapture: ({
    onCapture,
    onSerial,
    captureLabel = "Take photo",
  }: {
    onCapture: (p: unknown) => void;
    onSerial?: (s: string) => void;
    captureLabel?: string;
  }) => (
    <button
      type="button"
      onClick={() => {
        onSerial?.("53941");
        onCapture({
          blob: new Blob(["jpeg"], { type: "image/jpeg" }),
          width: 1204,
          height: 1600,
          capturedAt: "2026-11-06T09:00:00Z",
          blurScore: 250,
        });
      }}
    >
      {captureLabel}
    </button>
  ),
}));
const uploads: string[] = [];
vi.mock("@geo/api-client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@geo/api-client")>();
  return {
    ...actual,
    uploadPhoto: vi.fn((_geo: unknown, _blob: Blob, { kind }: { kind: string }) => {
      uploads.push(kind);
      return Promise.resolve({
        id:
          kind === "LABEL_PHOTO"
            ? "00000000-0000-0000-0000-00000000aaaa"
            : "00000000-0000-0000-0000-00000000bbbb",
        key: "k",
        kind,
        size_bytes: 4,
        width: 1204,
        height: 1600,
        blur_score: 250,
        brightness: 130,
        checks: { blur_ok: true, brightness_ok: true, duplicate: null },
        warnings: [],
      });
    }),
  };
});

const TOKEN = "AbCdEfGhIjKlMnOpQrStUv";
const sales = {
  id: "00000000-0000-0000-0000-000000000005",
  email: "priya@example.com",
  full_name: "Priya Sales",
  mobile: null,
  role: "SALES" as const,
  region: "West",
  is_active: true,
  last_login_at: null,
  created_at: "2026-01-01T00:00:00Z",
};
const ruby = {
  id: "00000000-0000-0000-0000-0000000000b1",
  name: "Ruby Hall Clinic",
  city: "Pune",
  state: null,
  address: null,
  lat: 18.531,
  lng: 73.877,
  region: null,
  status: "ACTIVE",
  distance_m: 2300,
};
const prefill = {
  image_id: "00000000-0000-0000-0000-00000000aaaa",
  serial: {
    value: "53941",
    source: "barcode",
    barcode: "53941",
    ocr: "53941",
    match: true,
    confidence: 1,
  },
  ref: {
    value: "825Dx",
    raw: "825Dx",
    allowed: true,
    confidence: 0.99,
    options: ["825D", "825Dx"],
  },
  mfg_date: { value: "2024-08-01", raw: "2024-08-01", confidence: 0.99 },
};
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

interface Options {
  outcome?: string;
  registerResponses?: Response[];
  prefillBody?: unknown;
  path?: string;
}

function setup(opts: Options = {}) {
  const sent: { path: string; body: unknown }[] = [];
  const registerResponses = opts.registerResponses ?? [];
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
      return json({ access_token: "t", token_type: "bearer", expires_in: 900, user: sales });
    if (path === "/api/v1/tags/resolve" || path === "/api/v1/tags/lookup") {
      const outcome = opts.outcome ?? "ready_to_register";
      return json({
        tag: { id: "00000000-0000-0000-0000-0000000000c1", code: "TG-0042", status: "UNASSIGNED" },
        asset: null,
        next_action: outcome === "ready_to_register" ? "register" : "none",
        outcome,
        message: `Message for ${outcome}`,
      });
    }
    if (path === "/api/v1/registrations/prefill") return json(opts.prefillBody ?? prefill);
    if (path === "/api/v1/hospitals" && req.method === "GET")
      return json({ items: [ruby], total: 1, limit: 20, offset: 0 });
    if (path === "/api/v1/hospitals" && req.method === "POST")
      return json(
        {
          ...ruby,
          id: "00000000-0000-0000-0000-0000000000b2",
          name: "Sahyadri",
          status: "PENDING_REVIEW",
        },
        201,
      );
    if (path === "/api/v1/registrations") {
      return (
        registerResponses.shift() ??
        json(
          {
            visit_id: "00000000-0000-0000-0000-0000000000d1",
            asset: {
              id: "00000000-0000-0000-0000-0000000000e1",
              serial_number: (body as { serial_number: string }).serial_number,
              ref_number: "825Dx",
              mfg_date: "2024-08-01",
              status: "PENDING_VERIFICATION",
              hospital: { id: ruby.id, name: ruby.name, city: ruby.city, status: "ACTIVE" },
              floor: "2",
              room: "Cath Lab 1",
              exact_location: null,
              condition: "GOOD",
            },
            tag:
              (body as { entry_method: string }).entry_method === "MANUAL"
                ? null
                : { id: "00000000-0000-0000-0000-0000000000c1", code: "TG-0042", status: "ACTIVE" },
            entry_method: (body as { entry_method: string }).entry_method,
            flags: ["gps_weak"],
            corrected_fields: {},
          },
          201,
        )
      );
    }
    return json({}, 404);
  });
  const geo = createGeoApi({ baseUrl: "http://localhost", fetch });
  void geo.session.restore();
  const view = () => {
    const router = createMemoryRouter(routes, {
      initialEntries: [opts.path ?? `/t/${TOKEN}/register`],
    });
    return render(
      <ApiProvider value={geo}>
        <Suspense fallback={<div>loading</div>}>
          <RouterProvider router={router} />
        </Suspense>
      </ApiProvider>,
    );
  };
  return { sent, view, fetch };
}

let gpsMode: "ok" | "denied" = "ok";

beforeEach(async () => {
  uploads.length = 0;
  gpsMode = "ok";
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
  // Fresh drafts for every test.
  const { purgeOldDrafts } = await import("../../capture/drafts");
  await purgeOldDrafts(new Date(Date.now() + 365 * 24 * 3600 * 1000));
});

afterEach(() => {
  vi.clearAllMocks();
});

async function throughLabel() {
  await userEvent.click(await screen.findByRole("button", { name: "Take label photo" }));
  return screen.findByRole("heading", { name: "Check details" });
}

async function throughToReview() {
  await throughLabel();
  await userEvent.click(screen.getByRole("button", { name: "Continue" }));
  await userEvent.click(await screen.findByRole("button", { name: /Ruby Hall Clinic/ }));
  await screen.findByRole("heading", { name: "Where is it" });
  await userEvent.type(screen.getByLabelText("Floor"), "2");
  await userEvent.type(screen.getByLabelText("Room"), "Cath Lab 1");
  await userEvent.click(screen.getByLabelText("Good"));
  await userEvent.click(screen.getByRole("button", { name: "Continue" }));
  await userEvent.click(await screen.findByRole("button", { name: "Take console photo" }));
  return screen.findByRole("heading", { name: "Review" });
}

describe("registration", () => {
  it("walks a salesperson from the label photo to a registered console", async () => {
    const { sent, view } = setup();
    view();
    await throughLabel();
    // Pre-filled from the label, with where each value came from.
    expect(screen.getByLabelText(/Serial number/)).toHaveValue("53941");
    expect(screen.getByText("Barcode")).toBeInTheDocument();
    expect(screen.getByLabelText(/Model \(REF\)/)).toHaveValue("825Dx");
    expect(screen.getByLabelText(/Manufacturing date/)).toHaveValue("2024-08-01");

    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByText("Nearest first, based on your location.")).toBeInTheDocument();
    expect(await screen.findByText(/Pune · 2\.3 km/)).toBeInTheDocument();
    const hospitalQuery = sent.find((r) => r.path === "/api/v1/hospitals");
    expect(hospitalQuery).toBeDefined();

    await userEvent.click(screen.getByRole("button", { name: /Ruby Hall Clinic/ }));
    await screen.findByRole("heading", { name: "Where is it" });
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Choose the console's condition");
    await userEvent.type(screen.getByLabelText("Floor"), "2");
    await userEvent.type(screen.getByLabelText("Room"), "Cath Lab 1");
    await userEvent.click(screen.getByLabelText("Good"));
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));

    await userEvent.click(await screen.findByRole("button", { name: "Take console photo" }));
    const summary = within(await screen.findByRole("region", { name: "Summary" }));
    expect(summary.getByText("Ruby Hall Clinic, Pune")).toBeInTheDocument();
    expect(summary.getByText("Floor 2 · Cath Lab 1")).toBeInTheDocument();
    expect(await screen.findByText("Location found")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Register console" }));
    expect(await screen.findByRole("heading", { name: "Console registered" })).toBeInTheDocument();
    expect(screen.getByText(/location was approximate/)).toBeInTheDocument();
    expect(uploads).toEqual(["LABEL_PHOTO", "VISIT_PHOTO"]);

    const body = sent.find((r) => r.path === "/api/v1/registrations")?.body as Record<
      string,
      unknown
    >;
    expect(body).toMatchObject({
      tag_token: TOKEN,
      label_image_id: "00000000-0000-0000-0000-00000000aaaa",
      photo_image_id: "00000000-0000-0000-0000-00000000bbbb",
      serial_number: "53941",
      ref_number: "825Dx",
      mfg_date: "2024-08-01",
      hospital_id: ruby.id,
      floor: "2",
      room: "Cath Lab 1",
      exact_location: null,
      condition: "GOOD",
      lat: 18.5204,
      lng: 73.8567,
      gps_accuracy_m: 9,
    });
    expect(body.submission_id).toMatch(/^[0-9a-f-]{36}$/);
  });

  it("marks edited values and supports a model that isn't in the list", async () => {
    const { sent, view } = setup();
    view();
    await throughLabel();
    const serial = screen.getByLabelText(/Serial number/);
    await userEvent.clear(serial);
    expect(screen.getByText("Edited")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Enter the serial number");
    await userEvent.type(serial, "53947");

    await userEvent.selectOptions(screen.getByLabelText(/Model \(REF\)/), "__other");
    await userEvent.type(screen.getByLabelText("Model as printed on the label"), "830X");
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    await screen.findByRole("heading", { name: "Hospital" });
    await userEvent.click(await screen.findByRole("button", { name: /Ruby Hall Clinic/ }));
    await userEvent.click(await screen.findByLabelText("Damaged"));
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    await userEvent.click(await screen.findByRole("button", { name: "Take console photo" }));
    await userEvent.click(await screen.findByRole("button", { name: "Register console" }));
    await screen.findByRole("heading", { name: "Console registered" });
    const body = sent.find((r) => r.path === "/api/v1/registrations")?.body as Record<
      string,
      unknown
    >;
    expect(body).toMatchObject({
      serial_number: "53947",
      ref_number: "830X",
      condition: "DAMAGED",
    });
  });

  it("warns when the barcode and the printed serial differ", async () => {
    const { view } = setup({
      prefillBody: { ...prefill, serial: { ...prefill.serial, match: false } },
    });
    view();
    await throughLabel();
    expect(screen.getByRole("alert")).toHaveTextContent("look different");
  });

  it("adds a hospital that is missing from the list", async () => {
    const { sent, view } = setup();
    view();
    await throughLabel();
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    await userEvent.click(await screen.findByRole("button", { name: /not in the list/ }));
    await userEvent.type(screen.getByLabelText("Hospital name"), "Sahyadri");
    await userEvent.type(screen.getByLabelText("City"), "Pune");
    await userEvent.click(screen.getByRole("button", { name: "Add hospital" }));
    await screen.findByRole("heading", { name: "Where is it" });
    const created = sent.find((r) => r.path === "/api/v1/hospitals" && r.body)?.body;
    expect(created).toEqual({ name: "Sahyadri", city: "Pune", lat: 18.5204, lng: 73.8567 });
  });

  it("keeps the work on the phone and resumes after a reload", async () => {
    const { view } = setup();
    const first = view();
    await throughLabel();
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    await screen.findByRole("heading", { name: "Hospital" });
    first.unmount();

    view(); // reload
    expect(await screen.findByRole("heading", { name: "Hospital" })).toBeInTheDocument();
    expect(uploads).toEqual(["LABEL_PHOTO"]); // the photo isn't taken or uploaded again
  });

  it("explains server refusals and retries with the same submission", async () => {
    const serialTaken = json(
      {
        error: {
          code: "serial_already_registered",
          message: "A console with this serial number is already registered.",
          request_id: "r",
        },
      },
      409,
    );
    const { sent, view } = setup({ registerResponses: [serialTaken] });
    view();
    await throughToReview();
    await screen.findByText("Location found");
    await userEvent.click(screen.getByRole("button", { name: "Register console" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("already registered");
    await userEvent.click(screen.getByRole("button", { name: "Register console" }));
    await screen.findByRole("heading", { name: "Console registered" });
    const ids = sent
      .filter((r) => r.path === "/api/v1/registrations")
      .map((r) => (r.body as { submission_id: string }).submission_id);
    expect(ids).toHaveLength(2);
    expect(ids[0]).toBe(ids[1]);
  });

  it("needs a location before registering", async () => {
    gpsMode = "denied";
    const { view } = setup();
    view();
    await throughToReview();
    expect(await screen.findByText("Location is blocked")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Register console" })).toBeDisabled();
    expect(screen.getByText(/needs your location/)).toBeInTheDocument();
  });

  it("refuses tags that can't be registered", async () => {
    const { view } = setup({ outcome: "already_registered" });
    view();
    expect(
      await screen.findByRole("heading", { name: "Can't register this tag" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Message for already_registered")).toBeInTheDocument();
  });
});

describe("register step validation helpers", () => {
  it("checks the details", async () => {
    const { detailsProblems } = await import("./model");
    const ok = {
      serial: "53941",
      serialSource: "barcode" as const,
      ref: "825D",
      refOther: false,
      mfgDate: "2024-08-01",
    };
    expect(detailsProblems(ok)).toEqual([]);
    expect(detailsProblems({ ...ok, serial: "5 3" })).toHaveLength(1);
    expect(detailsProblems({ ...ok, ref: "" })).toHaveLength(1);
    expect(detailsProblems({ ...ok, mfgDate: "" })).toHaveLength(1);
    expect(detailsProblems({ ...ok, mfgDate: "2005-01-01" })).toHaveLength(1);
    await waitFor(() => {
      expect(detailsProblems({ ...ok, mfgDate: "2999-01-01" })).toHaveLength(1);
    });
  });
});

describe("tag not working: typed code or no tag", () => {
  it("registers on a tag whose printed code was typed", async () => {
    const { sent, view } = setup({ path: "/code/tg 42/register" });
    view();
    expect(await screen.findByText("Register console · tag TG-0042 (typed)")).toBeInTheDocument();
    await throughLabel();
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    await userEvent.click(await screen.findByRole("button", { name: /Ruby Hall Clinic/ }));
    await screen.findByRole("heading", { name: "Where is it" });
    await userEvent.click(screen.getByLabelText("Good"));
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    await userEvent.click(await screen.findByRole("button", { name: "Take console photo" }));
    await screen.findByRole("heading", { name: "Review" });
    await screen.findByText("Location found");
    await userEvent.click(screen.getByRole("button", { name: "Register console" }));
    expect(await screen.findByRole("heading", { name: "Console registered" })).toBeInTheDocument();

    expect(sent.find((r) => r.path === "/api/v1/tags/lookup")?.body).toEqual({ code: "TG-0042" });
    const body = sent.find((r) => r.path === "/api/v1/registrations")?.body as Record<
      string,
      unknown
    >;
    expect(body).toMatchObject({ entry_method: "TAG_CODE", tag_code: "TG-0042" });
    expect(body).not.toHaveProperty("tag_token");
  });

  it("registers a console without a tag, with a reason", async () => {
    const { sent, view } = setup({ path: "/register/no-tag" });
    view();
    expect(await screen.findByText("Register console · no tag")).toBeInTheDocument();
    await throughToReview();
    await screen.findByText("Location found");
    const register = screen.getByRole("button", { name: "Register console" });
    expect(register).toBeDisabled(); // the reason is required

    await userEvent.click(screen.getByLabelText("Other"));
    await userEvent.type(screen.getByLabelText("Describe the reason"), "Te");
    expect(register).toBeDisabled();
    await userEvent.click(screen.getByLabelText("Tag missing"));
    expect(register).toBeEnabled();
    await userEvent.click(register);

    expect(await screen.findByRole("heading", { name: "Console registered" })).toBeInTheDocument();
    expect(screen.getByText("No tag yet")).toBeInTheDocument();
    expect(screen.getByText(/registered without a tag/)).toBeInTheDocument();
    expect(sent.some((r) => r.path.startsWith("/api/v1/tags/"))).toBe(false);
    const body = sent.find((r) => r.path === "/api/v1/registrations")?.body as Record<
      string,
      unknown
    >;
    expect(body).toMatchObject({ entry_method: "MANUAL", manual_reason: "Tag missing" });
    expect(body).not.toHaveProperty("tag_token");
  });

  it("refuses a typed code that isn't a tag code", async () => {
    const { view } = setup({ path: "/code/hello/register" });
    view();
    expect(await screen.findByRole("heading", { name: "Invalid tag" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back" })).toHaveAttribute("href", "/code");
  });
});
