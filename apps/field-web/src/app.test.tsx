import { createGeoApi } from "@geo/api-client";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Suspense } from "react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { describe, expect, it, vi } from "vitest";

import { VerifyTip } from "./pages/common/tips";
import { RouteError } from "./pages/RouteError";
import { routes } from "./routes";
import { ApiProvider } from "@geo/react-session";

const engineer = {
  id: "00000000-0000-0000-0000-000000000009",
  email: "ravi@example.com",
  full_name: "Ravi Kumar",
  mobile: null,
  role: "ENGINEER" as const,
  region: "North",
  is_active: true,
  last_login_at: null,
  created_at: "2026-01-01T00:00:00Z",
};
const TOKEN = "AbCdEfGhIjKlMnOpQrStUv";
const TAG = `/t/${TOKEN}`;
const console1 = {
  id: "00000000-0000-0000-0000-0000000000a1",
  serial_number: "SN825D00042",
  ref_number: "825D",
  model: null,
  status: "VERIFIED",
  hospital: {
    id: "00000000-0000-0000-0000-0000000000b1",
    name: "City Heart Hospital",
    city: "Pune",
  },
  floor: "2",
  room: "Cath Lab 1",
  exact_location: null,
  last_verified_at: null,
};
type Outcome =
  | "ready_to_register"
  | "ready_to_verify"
  | "already_registered"
  | "not_registered"
  | "asset_retired"
  | "tag_revoked";
function resolution(outcome: Outcome) {
  const action =
    outcome === "ready_to_register"
      ? "register"
      : outcome === "ready_to_verify"
        ? "verify"
        : "none";
  return {
    tag: { id: "00000000-0000-0000-0000-0000000000c1", code: "TG-0042", status: "ACTIVE" },
    asset: ["ready_to_verify", "already_registered"].includes(outcome) ? console1 : null,
    next_action: action,
    outcome,
    message: `Message for ${outcome}`,
  };
}
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

function setup(
  path: string,
  opts: {
    signedIn?: typeof engineer | null;
    loginOk?: boolean;
    offline?: boolean;
    resolve?: () => Response;
  } = {},
) {
  const { signedIn = null, loginOk = true } = opts;
  const network = { offline: opts.offline ?? false };
  const fetch = vi.fn<typeof globalThis.fetch>(async (input) => {
    const url = input instanceof Request ? input.url : input.toString();
    if (network.offline) throw new TypeError("Failed to fetch");
    if (url.endsWith("/auth/refresh")) {
      return signedIn
        ? json({ access_token: "t", token_type: "bearer", expires_in: 900, user: signedIn })
        : json({ error: { code: "invalid_token", message: "Session expired" } }, 401);
    }
    if (url.endsWith("/auth/login")) {
      return loginOk
        ? json({ access_token: "t", token_type: "bearer", expires_in: 900, user: engineer })
        : json(
            { error: { code: "invalid_credentials", message: "Invalid email or password" } },
            401,
          );
    }
    if (url.endsWith("/auth/logout")) return new Response(null, { status: 204 });
    if (url.endsWith("/api/v1/tags/resolve")) {
      return opts.resolve ? opts.resolve() : json(resolution("ready_to_verify"));
    }
    return json({}, 404);
  });
  const geo = createGeoApi({
    baseUrl: "http://localhost",
    fetch,
  });
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  void geo.session.restore();
  render(
    <ApiProvider value={geo}>
      <Suspense fallback={<div>loading</div>}>
        <RouterProvider router={router} />
      </Suspense>
    </ApiProvider>,
  );
  return { router, fetch, network };
}

describe("field app", () => {
  it("resumes the tapped tag after signing in", async () => {
    const { router } = setup(TAG);
    expect(
      await screen.findByText("Sign in to continue with the tag you tapped."),
    ).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Email"), "ravi@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "Field-work-2026");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => {
      expect(router.state.location.pathname).toBe(TAG);
    });
    expect(await screen.findByRole("heading", { name: "Verify console" })).toBeInTheDocument();
  });

  it("shows server errors on failed login", async () => {
    setup("/login", { loginOk: false });
    await userEvent.type(await screen.findByLabelText("Email"), "ravi@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "wrong-pass-1");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid email or password");
  });

  it("validates input before calling the server", async () => {
    const { fetch } = setup("/login");
    await userEvent.click(await screen.findByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Enter your email address.")).toBeInTheDocument();
    expect(screen.getByText("Enter your password.")).toBeInTheDocument();

    // A placeholder pasted by mistake: only the email is wrong, and it says why.
    await userEvent.type(screen.getByLabelText("Email"), "e2e.engineer.<run> @example.com");
    await userEvent.type(screen.getByLabelText("Password"), "Field-work-2026");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText(/This isn't a valid email address/)).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText("Password")).toHaveAttribute("aria-invalid", "false");
    expect(screen.queryByText("Enter your password.")).not.toBeInTheDocument();

    // Editing the email clears its message.
    await userEvent.type(screen.getByLabelText("Email"), "x");
    expect(screen.queryByText(/This isn't a valid email address/)).not.toBeInTheDocument();
    expect(
      fetch.mock.calls.some(([u]) =>
        String(u instanceof Request ? u.url : u).endsWith("/auth/login"),
      ),
    ).toBe(false);
  });

  it("greets a signed-in engineer with tap instructions", async () => {
    setup("/", { signedIn: engineer });
    expect(await screen.findByText("Hello, Ravi")).toBeInTheDocument();
    expect(screen.getByText("Tap a console's NFC tag")).toBeInTheDocument();
  });

  it("keeps sign out in the account menu, which closes on Escape or a tap outside", async () => {
    const { router, fetch } = setup("/", { signedIn: engineer });
    const account = await screen.findByRole("button", { name: "Account" });
    expect(screen.queryByRole("button", { name: "Sign out" })).not.toBeInTheDocument();

    await userEvent.click(account);
    expect(account).toHaveAttribute("aria-expanded", "true");
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("button", { name: "Sign out" })).not.toBeInTheDocument();

    await userEvent.click(account);
    await userEvent.click(screen.getByText("Tap a console's NFC tag"));
    expect(screen.queryByRole("button", { name: "Sign out" })).not.toBeInTheDocument();

    await userEvent.click(account);
    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/login");
    });
    expect(
      fetch.mock.calls.some(([input]) =>
        String(input instanceof Request ? input.url : input).endsWith("/auth/logout"),
      ),
    ).toBe(true);
  });

  it("rejects malformed tag links", async () => {
    setup("/t/bad", { signedIn: engineer });
    expect(await screen.findByText("Invalid tag link")).toBeInTheDocument();
  });

  it("sends admin accounts to the dashboard", async () => {
    setup("/", { signedIn: { ...engineer, role: "ADMIN" as never } });
    expect(await screen.findByText("Use the admin dashboard")).toBeInTheDocument();
  });
});

describe("guidance (E7-6)", () => {
  it("shows the home tour once, then not again by itself", async () => {
    localStorage.setItem("geo.tours.auto", "on");
    setup("/", { signedIn: engineer });
    expect(await screen.findByText("Tap the tag on the console")).toBeInTheDocument();
    expect(screen.getByText("1 of 4")).toBeInTheDocument(); // engineers also get "Tag not working?"
    await userEvent.click(screen.getByRole("button", { name: /Close/ }));
    await waitFor(() => {
      expect(screen.queryByText("Tap the tag on the console")).not.toBeInTheDocument();
    });
    expect(JSON.parse(localStorage.getItem(`geo.guide.seen.${engineer.id}`) ?? "[]")).toContain(
      "home-tour",
    );
  });

  it("replays the tour and brings the tips back from the account menu", async () => {
    localStorage.setItem(`geo.guide.seen.${engineer.id}`, JSON.stringify(["verify-photo"]));
    setup("/", { signedIn: engineer });
    await userEvent.click(await screen.findByRole("button", { name: "Account" }));
    await userEvent.click(screen.getByRole("button", { name: "Show me around" }));
    expect(await screen.findByText("Tap the tag on the console")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Close/ }));
    await userEvent.click(screen.getByRole("button", { name: "Account" }));
    await userEvent.click(screen.getByRole("button", { name: "Show tips again" }));
    expect(screen.getByText(/Tips will show again/)).toBeInTheDocument();
    expect(localStorage.getItem(`geo.guide.seen.${engineer.id}`)).toBeNull();
  });

  it("shows a first-time tip until it is dismissed", async () => {
    const geo = createGeoApi({
      baseUrl: "http://localhost",
      fetch: vi.fn<typeof globalThis.fetch>(async () =>
        json({ access_token: "t", token_type: "bearer", expires_in: 900, user: engineer }),
      ),
    });
    await geo.session.restore();
    const view = render(
      <ApiProvider value={geo}>
        <VerifyTip step={0} />
      </ApiProvider>,
    );
    expect(screen.getByRole("complementary", { name: /A fresh photo/ })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Got it" }));
    expect(screen.queryByRole("complementary")).not.toBeInTheDocument();
    view.unmount();
    render(
      <ApiProvider value={geo}>
        <VerifyTip step={0} />
      </ApiProvider>,
    );
    expect(screen.queryByRole("complementary")).not.toBeInTheDocument(); // remembered
  });
});

describe("offline and errors", () => {
  it("shows a no-connection screen instead of the login page, and recovers", async () => {
    const { router, network } = setup(TAG, { signedIn: engineer, offline: true });
    expect(await screen.findByRole("heading", { name: "No connection" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe(TAG); // not bounced to /login

    network.offline = false;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("heading", { name: "Verify console" })).toBeInTheDocument();
  });

  it("retries automatically when the phone comes back online", async () => {
    const { network } = setup("/", { signedIn: engineer, offline: true });
    expect(await screen.findByRole("heading", { name: "No connection" })).toBeInTheDocument();
    network.offline = false;
    window.dispatchEvent(new Event("online"));
    expect(await screen.findByText("Hello, Ravi")).toBeInTheDocument();
  });

  it("replaces the router's developer error page when a screen fails to load", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    const Broken = () => {
      throw new TypeError("Failed to fetch dynamically imported module: /assets/TagPage.js");
    };
    const router = createMemoryRouter(
      [{ errorElement: <RouteError />, children: [{ path: "/", element: <Broken /> }] }],
      { initialEntries: ["/"] },
    );
    render(<RouterProvider router={router} />);
    expect(await screen.findByRole("heading", { name: "Update available" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reload" })).toBeInTheDocument();
  });
});

describe("keep me signed in", () => {
  it("is on by default and can be turned off for shared phones", async () => {
    const { fetch } = setup("/login");
    const box = await screen.findByRole("checkbox", { name: "Keep me signed in on this phone" });
    expect(box).toBeChecked();
    await userEvent.click(box);
    expect(screen.getByText(/signed out when you close the browser/)).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Email"), "ravi@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "Field-work-2026");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await screen.findByText("Hello, Ravi");

    const loginCall = fetch.mock.calls.find(([u]) =>
      String(u instanceof Request ? u.url : u).endsWith("/auth/login"),
    );
    expect(JSON.parse(loginCall?.[1]?.body as string)).toMatchObject({ remember: false });
  });
});

describe("tag landing", () => {
  const resolveCalls = (fetch: ReturnType<typeof setup>["fetch"]) =>
    fetch.mock.calls.filter(([input]) =>
      String(input instanceof Request ? input.url : input).endsWith("/tags/resolve"),
    );

  it("sends the token in the POST body, never in the API path", async () => {
    const { fetch } = setup(TAG, { signedIn: engineer });
    await screen.findByRole("heading", { name: "Verify console" });
    const calls = resolveCalls(fetch);
    expect(calls).toHaveLength(1); // one tap = one resolve (= one audit entry)
    const request = calls[0]![0] as Request;
    expect(request.method).toBe("POST");
    expect(request.url).not.toContain(TOKEN);
    expect(await request.clone().json()).toEqual({ token: TOKEN });
  });

  it("shows the console and starts verification for an engineer", async () => {
    const { router } = setup(TAG, { signedIn: engineer });
    expect(await screen.findByText("SN825D00042")).toBeInTheDocument();
    expect(screen.getByText("City Heart Hospital, Pune")).toBeInTheDocument();
    expect(screen.getByText("Floor 2 · Cath Lab 1")).toBeInTheDocument();
    expect(screen.getByText("Never")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Start verification" }));
    await waitFor(() => {
      expect(router.state.location.pathname).toBe(`${TAG}/verify`);
    });
    expect(await screen.findByRole("heading", { name: "Console photo" })).toBeInTheDocument();
  });

  it("sends sales staff to registration for a new tag", async () => {
    const { router } = setup(TAG, {
      signedIn: { ...engineer, role: "SALES" as never },
      resolve: () => json(resolution("ready_to_register")),
    });
    expect(await screen.findByRole("heading", { name: "New tag TG-0042" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Register this console" }));
    await waitFor(() => {
      expect(router.state.location.pathname).toBe(`${TAG}/register`);
    });
  });

  it.each([
    ["already_registered", "Already registered", true],
    ["not_registered", "Not registered yet", false],
    ["asset_retired", "Console retired", false],
    ["tag_revoked", "Tag no longer in use", false],
  ] as const)("explains the %s outcome", async (outcome, heading, showsConsole) => {
    setup(TAG, { signedIn: engineer, resolve: () => json(resolution(outcome)) });
    expect(await screen.findByRole("heading", { name: heading })).toBeInTheDocument();
    expect(screen.getByText(`Message for ${outcome}`)).toBeInTheDocument();
    expect(screen.queryByText("SN825D00042") !== null).toBe(showsConsole);
    expect(screen.queryByRole("button", { name: /Start verification|Register/ })).toBeNull();
  });

  it("explains an unknown tag", async () => {
    setup(TAG, {
      signedIn: engineer,
      resolve: () =>
        json({ error: { code: "tag_not_found", message: "This tag isn't recognised." } }, 404),
    });
    expect(await screen.findByRole("heading", { name: "Tag not recognised" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("offers a retry when the network drops while opening the tag", async () => {
    let fail = true;
    setup(TAG, {
      signedIn: engineer,
      resolve: () => {
        if (fail) throw new TypeError("Failed to fetch");
        return json(resolution("ready_to_verify"));
      },
    });
    expect(await screen.findByRole("heading", { name: "No connection" })).toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("heading", { name: "Verify console" })).toBeInTheDocument();
  });

  it("asks the user to slow down when rate limited", async () => {
    setup(TAG, { signedIn: engineer, resolve: () => json({}, 429) });
    expect(await screen.findByRole("heading", { name: "Too many taps" })).toBeInTheDocument();
  });

  it("does not call the API for links that aren't tag links", async () => {
    const { fetch } = setup("/t/bad", { signedIn: engineer });
    expect(await screen.findByText("Invalid tag link")).toBeInTheDocument();
    expect(resolveCalls(fetch)).toHaveLength(0);
  });
});
