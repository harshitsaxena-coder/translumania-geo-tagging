import "fake-indexeddb/auto";

import { createGeoApi } from "@geo/api-client";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Suspense } from "react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiProvider } from "@geo/react-session";

import { routes } from "../../routes";
import { newVerifyState, visitBody } from "../verify/model";
import { canonicalCode } from "./code";

const TOKEN = "AbCdEfGhIjKlMnOpQrStUv";
type Role = "SALES" | "ENGINEER";

const user = (role: Role) => ({
  id: "00000000-0000-0000-0000-000000000007",
  email: "meera@example.com",
  full_name: "Meera Field",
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
  status: "PENDING_VERIFICATION",
  hospital: { id: "h1", name: "Ruby Hall Clinic", city: "Pune" },
  floor: "2",
  room: "Cath Lab 1",
  exact_location: null,
  condition: "GOOD",
  last_verified_at: null,
  distance_m: 40,
};
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

function answer(outcome: string, status = "UNASSIGNED") {
  const next =
    outcome === "ready_to_register"
      ? "register"
      : outcome === "ready_to_verify"
        ? "verify"
        : "none";
  return json({
    tag: { id: "00000000-0000-0000-0000-0000000000c1", code: "TG-0042", status },
    asset: outcome === "ready_to_verify" ? console53941 : null,
    next_action: next,
    outcome,
    message: `Message for ${outcome}`,
  });
}

interface Options {
  role?: Role;
  path: string;
  lookup?: () => Response;
  resolve?: () => Response;
  untagged?: unknown[];
}

function setup(opts: Options) {
  const sent: { path: string; body: unknown }[] = [];
  const fetch = vi.fn<typeof globalThis.fetch>(async (input) => {
    const req = input instanceof Request ? input : new Request(input);
    const url = new URL(req.url);
    const path = url.pathname;
    const body: unknown =
      req.method === "POST"
        ? await req
            .clone()
            .json()
            .catch(() => null)
        : null;
    sent.push({ path: path + url.search, body });
    if (path.endsWith("/auth/refresh"))
      return json({
        access_token: "t",
        token_type: "bearer",
        expires_in: 900,
        user: user(opts.role ?? "SALES"),
      });
    if (path === "/api/v1/tags/lookup") return opts.lookup?.() ?? answer("ready_to_register");
    if (path === "/api/v1/tags/resolve") return opts.resolve?.() ?? answer("ready_to_register");
    if (path === "/api/v1/consoles/untagged")
      return json({ items: opts.untagged ?? [console53941], radius_m: 2000 });
    if (path === "/api/v1/tags/fit")
      return json({
        id: "00000000-0000-0000-0000-0000000000c1",
        code: "TG-0042",
        status: "ACTIVE",
        asset: null,
        assigned_at: null,
        revoked_at: null,
        revoke_reason: null,
        replaced_by_id: null,
        created_at: "2026-11-17T00:00:00Z",
      });
    if (path === "/api/v1/settings/extra-fields") return json({ fields: [] });
    return json({}, 404);
  });
  const geo = createGeoApi({ baseUrl: "http://localhost", fetch });
  void geo.session.restore();
  const router = createMemoryRouter(routes, { initialEntries: [opts.path] });
  render(
    <ApiProvider value={geo}>
      <Suspense fallback={<div>loading</div>}>
        <RouterProvider router={router} />
      </Suspense>
    </ApiProvider>,
  );
  return { sent, router };
}

beforeEach(() => {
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
});

afterEach(() => {
  vi.clearAllMocks();
});

describe("tag codes", () => {
  it.each([
    ["TG-0042", "TG-0042"],
    ["tg 42", "TG-0042"],
    ["42", "TG-0042"],
    [" TG-00042 ", "TG-0042"],
    ["TG-12345", "TG-12345"],
    ["TG", null],
    ["TG-42A", null],
    ["", null],
  ])("reads %j as %j", (typed, canonical) => {
    expect(canonicalCode(typed)).toBe(canonical);
  });
});

describe("type the tag code", () => {
  it("finds the tag by its code and offers the next step", async () => {
    const { sent, router } = setup({ path: "/code" });
    await userEvent.click(await screen.findByRole("button", { name: "Find the tag" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Type the code printed next to the tag");
    expect(sent.some((r) => r.path === "/api/v1/tags/lookup")).toBe(false);

    await userEvent.type(screen.getByLabelText("Tag code"), "tg 42");
    await userEvent.click(screen.getByRole("button", { name: "Find the tag" }));
    expect(await screen.findByRole("heading", { name: "New tag TG-0042" })).toBeInTheDocument();
    expect(screen.getByText(/an administrator will check this visit/)).toBeInTheDocument();
    expect(sent.find((r) => r.path === "/api/v1/tags/lookup")?.body).toEqual({ code: "TG-0042" });
    // A typed code can't be used to fit a tag: that needs the working tag itself.
    expect(screen.queryByText(/Fit this tag/)).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Register this console" }));
    expect(router.state.location.pathname).toBe("/code/TG-0042/register");
  });

  it("explains an unknown code and too many tries", async () => {
    const responses = [
      json({ error: { code: "tag_not_found", message: "No tag with TG-0042 exists." } }, 404),
      json({ error: { code: "rate_limited", message: "Too many attempts." } }, 429),
    ];
    setup({ path: "/code", lookup: () => responses.shift() ?? answer("ready_to_register") });
    await userEvent.type(await screen.findByLabelText("Tag code"), "42");
    await userEvent.click(screen.getByRole("button", { name: "Find the tag" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("No tag with TG-0042 exists.");
    await userEvent.click(screen.getByRole("button", { name: "Find the tag" }));
    expect(await screen.findByText(/Too many tries/)).toBeInTheDocument();
  });

  it("offers registering without a tag to sales staff only", async () => {
    setup({ path: "/code", role: "SALES" });
    expect(await screen.findByRole("link", { name: /No tag, or the code/ })).toHaveAttribute(
      "href",
      "/register/no-tag",
    );
  });

  it("does not offer registering to engineers, who verify by code instead", async () => {
    const { router } = setup({
      path: "/code",
      role: "ENGINEER",
      lookup: () => answer("ready_to_verify", "ACTIVE"),
    });
    await screen.findByLabelText("Tag code");
    expect(screen.queryByRole("link", { name: /No tag, or the code/ })).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Tag code"), "TG-0042");
    await userEvent.click(screen.getByRole("button", { name: "Find the tag" }));
    await userEvent.click(await screen.findByRole("button", { name: "Start verification" }));
    expect(router.state.location.pathname).toBe("/code/TG-0042/verify");
    expect(await screen.findByText("Verify console · tag TG-0042 (typed)")).toBeInTheDocument();
  });

  it("refuses engineers registering without a tag", async () => {
    setup({ path: "/register/no-tag", role: "ENGINEER" });
    expect(await screen.findByText("Only sales staff register consoles.")).toBeInTheDocument();
  });

  it("sends the typed code with the visit", () => {
    const state = newVerifyState("TG-0042", console53941 as never);
    state.photo = { image: { id: "p1" } as never };
    state.details.condition = "GOOD";
    const body = visitBody(
      state,
      { method: "TAG_CODE", tagCode: "TG-0042" },
      {
        lat: 1,
        lng: 2,
        accuracy: 5,
        capturedAt: "2026-11-17T09:00:00Z",
      },
    );
    expect(body).toMatchObject({ entry_method: "TAG_CODE", tag_code: "TG-0042" });
    expect(body).not.toHaveProperty("tag_token");
  });
});

describe("fit a new tag", () => {
  it("is offered for a new tag that was tapped", async () => {
    setup({ path: `/t/${TOKEN}`, role: "ENGINEER", resolve: () => answer("not_registered") });
    expect(await screen.findByRole("link", { name: /Fit this tag/ })).toHaveAttribute(
      "href",
      `/t/${TOKEN}/fit`,
    );
  });

  it("fits the tag to the chosen console without a tag", async () => {
    const { sent } = setup({ path: `/t/${TOKEN}/fit` });
    expect(await screen.findByRole("heading", { name: "Fit this tag" })).toBeInTheDocument();
    const fit = screen.getByRole("button", { name: "Choose a console" });
    expect(fit).toBeDisabled();
    await userEvent.click(await screen.findByRole("button", { name: /53941/ }));
    await userEvent.click(screen.getByRole("button", { name: "Fit tag to 53941" }));
    expect(await screen.findByRole("heading", { name: "Tag fitted" })).toBeInTheDocument();
    expect(sent.find((r) => r.path === "/api/v1/tags/fit")?.body).toEqual({
      token: TOKEN,
      asset_id: console53941.id,
    });
    expect(sent.some((r) => r.path.startsWith("/api/v1/consoles/untagged?lat=18.5204"))).toBe(true);
  });

  it("says when no console nearby is waiting for a tag", async () => {
    setup({ path: `/t/${TOKEN}/fit`, untagged: [] });
    expect(await screen.findByText(/No consoles without a tag/)).toBeInTheDocument();
  });

  it("refuses a tag that is already in use", async () => {
    setup({ path: `/t/${TOKEN}/fit`, resolve: () => answer("already_registered", "ACTIVE") });
    expect(await screen.findByRole("heading", { name: "Tag already in use" })).toBeInTheDocument();
  });
});
