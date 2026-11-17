import { readFileSync } from "node:fs";

import { expect, test, type Page } from "@playwright/test";

import { ADMIN_EMAIL, ADMIN_PASSWORD, ADMIN_URL } from "./env";
import { signIn } from "./helpers";

const MAILPIT_URL = process.env.E2E_MAILPIT_URL ?? "http://localhost:8025";

// Runs after the field tests (project dependency): their visits raised alerts and created the
// consoles and visits the dashboard shows. One sign-in for the whole file: the gateway allows
// 10 sign-ins a minute, and the field tests have just used many of them.
test.describe.serial("admin: alerts and dashboard", () => {
  let page: Page;

  test.beforeAll(async ({ browser }) => {
    test.setTimeout(150_000); // signIn may wait for the sign-in limit to refill
    page = await (await browser.newContext({ viewport: { width: 1440, height: 900 } })).newPage();
    await page.goto(`${ADMIN_URL}/login`);
    await signIn(page, ADMIN_EMAIL, ADMIN_PASSWORD);
    await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  });

  test.afterAll(async () => {
    await page.context().close();
  });

  test("alert email reached the local inbox (Mailpit)", async ({ request }) => {
    // The API sends from its outbox every 15 s; give it up to a minute.
    await expect
      .poll(
        async () => {
          const res = await request.get(`${MAILPIT_URL}/api/v1/messages?limit=100`);
          return res.ok() ? JSON.stringify(await res.json()) : "";
        },
        { timeout: 60_000, intervals: [2_000] },
      )
      .toContain("[Geo Tagging] Exception: Location mismatch");
  });

  test("admin reviews the location alert and approves the relocation", async () => {
    await page.getByRole("menuitem", { name: /Alerts/ }).click();
    await expect(page.getByRole("heading", { name: "Alerts" })).toBeVisible();

    await page.getByLabel("Filter by type").click();
    await page.getByTitle("Location", { exact: true }).click();
    const first = page.getByRole("row").nth(1);
    await expect(first).toContainText("Exception");
    await first.getByRole("button", { name: "Location mismatch" }).click();

    const drawer = page.getByRole("dialog");
    await expect(
      drawer.getByText(/You are 2\.0 km from where this console was registered/).first(),
    ).toBeVisible();
    await expect(drawer.getByRole("table", { name: "Record and visit" })).toBeVisible();
    await expect(drawer.getByAltText("Console photo")).toBeVisible();
    await expect(page).toHaveURL(/\/alerts\?alert=/); // shareable link, as used in the emails

    await drawer.getByRole("button", { name: "Approve relocation" }).click();
    const modal = page.getByRole("dialog").filter({ hasText: "Where the engineer stood" });
    await modal.getByLabel("Note").fill("E2E: console moved to the new block");
    await modal.getByRole("button", { name: "Approve relocation" }).click();
    await expect(drawer.getByText(/E2E: console moved to the new block/)).toBeVisible();
    await expect(drawer.getByRole("region", { name: "Actions" })).toHaveCount(0);
  });

  test("maps: Google Maps when configured, otherwise our own tiles; nothing else external", async () => {
    // Google Maps is the primary map when the build has a key (E13-4); without one (CI) the
    // dashboard uses our own OpenStreetMap tiles. Either way only that provider is contacted.
    const GOOGLE = new Set([
      "https://maps.googleapis.com",
      "https://maps.gstatic.com",
      "https://fonts.googleapis.com",
      "https://fonts.gstatic.com",
    ]);
    const tileStatuses: number[] = [];
    const foreign = new Set<string>();
    const onResponse = (r: { url: () => string; status: () => number }) => {
      const url = new URL(r.url());
      if (url.pathname.startsWith("/tiles/")) tileStatuses.push(r.status());
      if (url.origin !== new URL(ADMIN_URL).origin) foreign.add(url.origin);
    };
    page.on("response", onResponse);
    try {
      await page.goto(`${ADMIN_URL}/`);
      const map = page.getByRole("region", { name: "Map of consoles coloured by status" });
      await expect(map).toBeVisible();
      const google = map.locator(".gm-style");
      const osm = map.locator(".leaflet-tile-loaded");
      await expect(google.or(osm).first()).toBeVisible({ timeout: 20_000 });
      if (await google.count()) {
        await expect(page.getByText("For development purposes only")).toHaveCount(0); // key OK
        await expect(map.getByText("Satellite", { exact: true })).toBeVisible(); // map type switch
      } else {
        await expect(map.locator(".leaflet-control-attribution")).toContainText("OpenStreetMap");
        expect(tileStatuses.length).toBeGreaterThan(0);
        expect(new Set(tileStatuses)).toEqual(new Set([206])); // byte ranges, not the whole file
      }
      const usedGoogle = (await google.count()) > 0;

      await page.goto(`${ADMIN_URL}/consoles?view=map`);
      await expect(
        page.getByRole("region", { name: "Map of the consoles matching the filters" }),
      ).toBeVisible();
      await expect(page.getByText(/with a recorded position/)).toBeVisible();

      await page.goto(`${ADMIN_URL}/consoles?sort=-registered`);
      await page.locator("tbody a.strong-link").first().click();
      await expect(page.getByRole("region", { name: /^Map of console / })).toBeVisible();
      const unexpected = [...foreign].filter((o) => !(usedGoogle && GOOGLE.has(o)));
      expect(unexpected).toEqual([]); // no other third-party requests
    } finally {
      page.off("response", onResponse);
    }
  });

  test("admin browses consoles, edits one, and sees its history, audit and visits", async () => {
    // Overview has real numbers.
    await page.goto(`${ADMIN_URL}/`);
    const consolesTile = page.getByRole("region", { name: "Consoles", exact: true });
    await expect(consolesTile).not.toContainText("–");

    // Newest console first (shareable URL with the sort).
    await page.goto(`${ADMIN_URL}/consoles?sort=-registered`);
    await expect(page.getByRole("menuitem", { name: /Consoles/ })).toHaveClass(/selected/);
    const first = page.locator("tbody a.strong-link").first();
    const serial = (await first.textContent()) ?? "";
    expect(serial).toMatch(/^E2E/);
    await first.click();
    await expect(page.getByRole("heading", { name: serial })).toBeVisible();

    // History: the registration with its photos.
    const history = page.getByRole("list", { name: "Visits" });
    await expect(history.getByText("Registration")).toBeVisible();
    await expect(history.getByAltText(/photo/).first()).toBeVisible();

    // Correct the exact location; the change is in the audit trail.
    const note = `E2E corner ${Date.now().toString(36)}`;
    await page.getByRole("button", { name: /Edit details/ }).click();
    await page.getByLabel("Exact location").fill(note);
    await page.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByText(note)).toBeVisible();
    await page.getByRole("tab", { name: "Audit trail" }).click();
    await expect(page.getByRole("tabpanel", { name: "Audit trail" })).toContainText(`→ ${note}`);

    // Visits page lists this console's visits; Engineers tab shows activity.
    await page.getByRole("menuitem", { name: /Visits/ }).click();
    await expect(page.getByRole("heading", { name: "Visits" })).toBeVisible();
    await expect(page.getByRole("link", { name: serial }).first()).toBeVisible();
    await page.getByRole("tab", { name: "Engineers" }).click();
    await expect(page.getByRole("table")).toContainText(/E2E/i);
  });

  test("admin downloads the filtered consoles as CSV", async () => {
    await page.goto(`${ADMIN_URL}/consoles?sort=-registered`);
    const serial = (await page.locator("tbody a.strong-link").first().textContent()) ?? "";
    const [download] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: /Download CSV/ }).click(),
    ]);
    expect(download.suggestedFilename()).toMatch(/^consoles-\d{4}-\d{2}-\d{2}\.csv$/);
    const text = readFileSync(await download.path(), "utf8");
    expect(text.startsWith("﻿Serial,REF,Model,Status,Hospital")).toBe(true);
    expect(text).toContain(serial);
    await expect(page.getByText(/^Downloaded \d+ rows?$/)).toBeVisible();
    await download.delete();
  });

  test("admin changes a rule in Settings, and puts it back", async () => {
    await page.getByRole("menuitem", { name: /Settings/ }).click();
    const overdue = page.getByLabel("Overdue after");
    await expect(overdue).toHaveValue("60");
    const card = page.locator(".ant-card").filter({ has: overdue });
    for (const value of ["61", "60"]) {
      await overdue.fill(value);
      await card.getByRole("button", { name: "Save visits" }).click();
      await expect(page.getByText("Visits saved. Applies to the next visit.").last()).toBeVisible();
      await expect(card.getByRole("button", { name: "Save visits" })).toBeDisabled();
    }
    await page.reload();
    await expect(page.getByLabel("Overdue after")).toHaveValue("60");
    await expect(card).toContainText(/Last changed .* by /);
  });

  test("admin imports hospitals from a CSV and sees them on the list", async () => {
    const tag = Date.now().toString(36);
    const name = `E2E Hospital ${tag}`;
    await page.getByRole("menuitem", { name: /Hospitals/ }).click();
    await page.getByRole("button", { name: "Import hospitals" }).click();
    await expect(page.getByRole("heading", { name: "Import hospitals" })).toBeVisible();
    // Positions given in the file: no address lookup (no outside requests in tests).
    await page.locator('input[type="file"]').setInputFiles({
      name: "hospitals.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(
        "name,city,pincode,address,latitude,longitude\r\n" +
          // Far from the field tests' fake phone position (Pune), so it never crowds their list.
          `${name},Nagpur,440001,"1, Test Road",21.1458,79.0882\r\n` +
          `${name} bad,Nagpur,41,,,\r\n`,
      ),
    });
    await expect(page.getByText("1 new")).toBeVisible();
    await expect(page.getByText("pincode: should be 6 digits")).toBeVisible();
    await expect(
      page.getByRole("region", { name: "Map of the hospitals in the file" }),
    ).toBeVisible();
    await page.getByRole("button", { name: "Import 1 hospital" }).click();
    await expect(page.getByText("1 added, 0 updated, 0 already up to date.")).toBeVisible();

    await page.getByRole("button", { name: "See hospitals" }).click();
    await page.getByLabel("Search hospitals").fill(tag);
    const row = page.getByRole("row").filter({ hasText: name });
    await expect(row).toContainText("Active");
    await expect(row).toContainText("On the map");
  });
});
