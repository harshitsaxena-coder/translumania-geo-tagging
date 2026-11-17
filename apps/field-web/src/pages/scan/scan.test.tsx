import "fake-indexeddb/auto";

import { createGeoApi } from "@geo/api-client";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Suspense } from "react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiProvider } from "@geo/react-session";

import { routes } from "../../routes";

// The phone's live barcode scanner reports `liveSerial` (null: it read nothing).
let liveSerial: string | null = "53941";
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
        if (liveSerial) onSerial?.(liveSerial);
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
vi.mock("@geo/api-client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@geo/api-client")>();
  return {
    ...actual,
    uploadPhoto: vi.fn((_geo: unknown, _blob: Blob, { kind }: { kind: string }) =>
      Promise.resolve({
        id: kind === "LABEL_PHOTO" ? "label-1" : "photo-1",
        key: "k",
        kind,
        size_bytes: 4,
        width: 1204,
        height: 1600,
        blur_score: 250,
        brightness: 130,
        checks: {},
        warnings: [],
      }),
    ),
  };
});

const user = (role: "ENGINEER" | "SALES") => ({
  id: "00000000-0000-0000-0000-000000000006",
  email: "arjun@example.com",
  full_name: "Arjun Engineer",
  mobile: null,
  role,
  region: "West",
  is_active: true,
  last_login_at: null,
  created_at: "2026-01-01T00:00:00Z",
});
const console53941 = {
  id: "00000000-0000-0000-0000-0000000000e1",
  serial_number: "53941",
  ref_number: "825Dx",
  model: null,
  status: "VERIFIED",
  hospital: { id: "h1", name: "Ruby Hall Clinic", city: "Pune" },
  floor: "2",
  room: "Cath Lab 1",
  exact_location: "Left of the door",
  condition: "GOOD",
  last_verified_at: null,
  distance_m: null,
};
const nearbyList = [
  { ...console53941, distance_m: 35 },
  {
    ...console53941,
    id: "00000000-0000-0000-0000-0000000000e2",
    serial_number: "47074",
    room: "Cath Lab 2",
    distance_m: 1250,
  },
];
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

interface Options {
  role?: "ENGINEER" | "SALES";
  identify?: unknown;
  bySerial?: Response;
  path?: string;
}

function setup(opts: Options = {}) {
  const sent: { path: string; body: unknown }[] = [];
  const fetch = vi.fn<typeof globalThis.fetch>(async (input) => {
    const req = input instanceof Request ? input : new Request(input);
    const url = new URL(req.url);
    const body: unknown =
      req.method === "POST"
        ? await req
            .clone()
            .json()
            .catch(() => null)
        : null;
    sent.push({ path: url.pathname + url.search, body });
    if (url.pathname.endsWith("/auth/refresh"))
      return json({
        access_token: "t",
        token_type: "bearer",
        expires_in: 900,
        user: user(opts.role ?? "ENGINEER"),
      });
    if (url.pathname === "/api/v1/consoles/identify")
      return json(
        opts.identify ?? { serial: "53941", serial_source: "barcode", console: console53941 },
      );
    if (url.pathname.startsWith("/api/v1/consoles/by-serial/"))
      return opts.bySerial ?? json(console53941);
    if (url.pathname === "/api/v1/consoles/nearby")
      return json({ items: nearbyList, radius_m: 2000 });
    if (url.pathname === "/api/v1/visits")
      return json(
        {
          visit_id: "v1",
          outcome: "NEEDS_REVIEW",
          distance_m: 8,
          entry_method: (body as { entry_method: string }).entry_method,
          results: [
            {
              rule: "entry_method",
              result: "warn",
              message:
                "The console was identified from its label because the NFC tag wasn't used. The tag may need replacing.",
            },
          ],
          asset: {
            id: console53941.id,
            serial_number: "53941",
            status: "NEEDS_REVIEW",
            last_verified_at: null,
          },
          tag_code: null,
        },
        201,
      );
    return json({}, 404);
  });
  const geo = createGeoApi({ baseUrl: "http://localhost", fetch });
  void geo.session.restore();
  const router = createMemoryRouter(routes, { initialEntries: [opts.path ?? "/scan"] });
  render(
    <ApiProvider value={geo}>
      <Suspense fallback={<div>loading</div>}>
        <RouterProvider router={router} />
      </Suspense>
    </ApiProvider>,
  );
  const visits = () =>
    sent.filter((s) => s.path === "/api/v1/visits").map((s) => s.body as Record<string, unknown>);
  return { sent, visits, router };
}

beforeEach(async () => {
  liveSerial = "53941";
  Object.defineProperty(window, "isSecureContext", { value: true, configurable: true });
  Object.defineProperty(navigator, "geolocation", {
    configurable: true,
    value: {
      watchPosition: (success: PositionCallback) => {
        setTimeout(() => {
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

async function finishVerification() {
  await userEvent.click(await screen.findByRole("button", { name: "Take console photo" }));
  await screen.findByRole("heading", { name: "Check details" });
  await userEvent.click(screen.getByLabelText("Good"));
  await userEvent.click(screen.getByRole("button", { name: "Continue" }));
  const submit = await screen.findByRole("button", { name: "Submit verification" });
  await waitFor(() => {
    expect(submit).toBeEnabled();
  });
  await userEvent.click(submit);
  return screen.findByRole("heading", { name: "Needs review" });
}

describe("can't tap NFC (/scan)", () => {
  it("identifies the console from its label on the server, then verifies it", async () => {
    const { visits, sent } = setup();
    expect(await screen.findByRole("heading", { name: "Tag not working" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Scan the console label" }));
    await userEvent.click(await screen.findByRole("button", { name: "Take label photo" }));

    expect(
      await screen.findByRole("heading", { name: "Is this the console?" }),
    ).toBeInTheDocument();
    const card = screen.getByRole("region", { name: "Console" });
    expect(within(card).getByText("53941")).toBeInTheDocument();
    expect(within(card).getByText("Ruby Hall Clinic, Pune")).toBeInTheDocument();
    expect(sent.some((s) => s.path === "/api/v1/consoles/identify")).toBe(true);
    await userEvent.click(screen.getByRole("button", { name: "Yes, verify this console" }));

    // The usual verification steps, with the label scan in the header.
    expect(await screen.findByText("Verify console · label 53941")).toBeInTheDocument();
    expect(await finishVerification()).toBeInTheDocument();
    expect(screen.getByText(/tag may need replacing/)).toBeInTheDocument();
    expect(screen.getByText("Visit saved · serial 53941")).toBeInTheDocument();
    const [body] = visits();
    expect(body).toMatchObject({
      entry_method: "LABEL_SCAN",
      asset_id: console53941.id,
      label_image_id: "label-1",
      photo_image_id: "photo-1",
    });
    expect(body).not.toHaveProperty("tag_token");
  });

  it("falls back to the phone's barcode reading when the server can't read the label", async () => {
    const { sent } = setup({ identify: { serial: null, serial_source: null, console: null } });
    await userEvent.click(await screen.findByRole("button", { name: "Scan the console label" }));
    await userEvent.click(await screen.findByRole("button", { name: "Take label photo" }));
    expect(
      await screen.findByRole("heading", { name: "Is this the console?" }),
    ).toBeInTheDocument();
    expect(sent.some((s) => s.path === "/api/v1/consoles/by-serial/53941")).toBe(true);
  });

  it("explains an unregistered serial and offers the nearby list", async () => {
    setup({ identify: { serial: "99999", serial_source: "barcode", console: null } });
    await userEvent.click(await screen.findByRole("button", { name: "Scan the console label" }));
    await userEvent.click(await screen.findByRole("button", { name: "Take label photo" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No console with serial 99999 is registered.",
    );
    await userEvent.click(screen.getByRole("button", { name: "Choose nearby" }));
    expect(
      await screen.findByRole("heading", { name: "Choose a nearby console" }),
    ).toBeInTheDocument();
  });

  it("asks for a closer photo when neither the server nor the phone could read the label", async () => {
    liveSerial = null;
    setup({ identify: { serial: null, serial_source: null, console: null } });
    await userEvent.click(await screen.findByRole("button", { name: "Scan the console label" }));
    await userEvent.click(await screen.findByRole("button", { name: "Take label photo" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The label couldn't be read.");
    await userEvent.click(screen.getByRole("button", { name: "Retake" }));
    expect(await screen.findByRole("button", { name: "Take label photo" })).toBeInTheDocument();
  });

  it("lets the engineer choose a nearby console with a reason, as a last resort", async () => {
    const { visits, sent } = setup();
    await userEvent.click(await screen.findByRole("button", { name: /Can't read the label/ }));
    const list = await screen.findByRole("list", { name: "Consoles near you" });
    expect(sent.some((s) => s.path.startsWith("/api/v1/consoles/nearby?lat=18.5204"))).toBe(true);
    const picks = within(list).getAllByRole("button");
    expect(picks[0]).toHaveTextContent("53941");
    expect(picks[0]).toHaveTextContent("35 m");
    expect(picks[1]).toHaveTextContent("1.3 km");

    // Both a console and a reason are required; "Other" needs a description.
    await userEvent.click(screen.getByRole("button", { name: "Verify the chosen console" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Choose the console.");
    await userEvent.click(picks[1]!);
    expect(picks[1]).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(screen.getByLabelText("Other"));
    await userEvent.click(screen.getByRole("button", { name: "Verify the chosen console" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Describe the reason.");
    await userEvent.type(screen.getByLabelText("Describe the reason"), "Tag painted over");
    await userEvent.click(screen.getByRole("button", { name: "Verify the chosen console" }));

    expect(await screen.findByText("Verify console · 47074 (chosen nearby)")).toBeInTheDocument();
    await finishVerification();
    expect(visits()[0]).toMatchObject({
      entry_method: "MANUAL",
      asset_id: "00000000-0000-0000-0000-0000000000e2",
      manual_reason: "Tag painted over",
    });
  });

  it("tells sales staff that registration needs a working tag", async () => {
    setup({ role: "SALES" });
    expect(await screen.findByRole("note")).toHaveTextContent(
      "only service engineers can verify a console",
    );
    expect(
      screen.queryByRole("button", { name: "Scan the console label" }),
    ).not.toBeInTheDocument();
  });
});

describe("entry points", () => {
  it("home offers the fallback to engineers only", async () => {
    setup({ path: "/" });
    expect(await screen.findByRole("link", { name: /Tag not working\?/ })).toHaveAttribute(
      "href",
      "/scan",
    );
  });

  it("home sends sales staff to the tag code instead of the label scan", async () => {
    setup({ path: "/", role: "SALES" });
    await screen.findByText("Hello, Arjun");
    const link = screen.getByRole("link", { name: /Tag not working\?/ });
    expect(link).toHaveAttribute("href", "/code");
  });
});
