import { expect, test } from "@playwright/test";

import {
  ADMIN_EMAIL,
  ADMIN_PASSWORD,
  ADMIN_URL,
  engineerEmail,
  engineerPassword,
  FIELD_URL,
  GATEWAY_ONLY,
  NATIVE,
} from "./env";
import { signIn } from "./helpers";

test.describe.serial("admin dashboard", () => {
  test("sign in, create a field engineer, survive reload, sign out", async ({ page }) => {
    const consoleErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });

    await page.goto(`${ADMIN_URL}/users`);
    await expect(page).toHaveURL(/\/login$/);

    await signIn(page, ADMIN_EMAIL, ADMIN_PASSWORD);

    // Returned to the page originally requested.
    await expect(page).toHaveURL(/\/users$/);
    await expect(page.getByRole("heading", { name: "Users" })).toBeVisible();

    // Tokens never land in script-readable storage.
    const storage = await page.evaluate(() => ({
      local: JSON.stringify(localStorage),
      session: JSON.stringify(sessionStorage),
      cookies: document.cookie,
    }));
    expect(storage.local).not.toContain("ey");
    expect(storage.session).not.toContain("ey");
    expect(storage.cookies).not.toContain("geo_refresh");

    // Create an engineer.
    await page.getByRole("button", { name: /new user/i }).click();
    const drawer = page.getByRole("dialog");
    await drawer.getByLabel("Email").fill(engineerEmail);
    await drawer.getByLabel("Full name").fill("E2E Engineer");
    await drawer.getByLabel("Role").click();
    await page.getByTitle("Service engineer").click();
    await drawer.getByLabel("Initial password").fill(engineerPassword);
    await drawer.getByRole("button", { name: /create user/i }).click();
    await expect(page.getByText("User created")).toBeVisible();

    await page.getByLabel("Search users").fill(engineerEmail);
    await expect(page.getByRole("cell", { name: new RegExp(engineerEmail) })).toBeVisible();

    // Session survives a full reload via the httpOnly refresh cookie.
    await page.reload();
    await expect(page.getByRole("heading", { name: "Users" })).toBeVisible();

    // Sign out ends the session; reload stays signed out.
    await page.getByRole("button", { name: "Account menu" }).click();
    await page.getByText("Sign out").click();
    await expect(page).toHaveURL(/\/login$/);
    await page.goto(`${ADMIN_URL}/`);
    await expect(page).toHaveURL(/\/login$/);

    // Only the expected 401 from the signed-out session probe is allowed in the console.
    expect(consoleErrors.filter((e) => !e.includes("401"))).toEqual([]);
  });

  test("create test tags: CSV must be saved before closing, then revoke one", async ({ page }) => {
    await page.goto(`${ADMIN_URL}/tags`);
    await signIn(page, ADMIN_EMAIL, ADMIN_PASSWORD);
    await expect(page.getByRole("heading", { name: "NFC tags" })).toBeVisible();

    await page.getByRole("button", { name: /Create tags$/ }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("spinbutton").fill("2");
    await dialog.getByRole("button", { name: "Create tags" }).click();

    await expect(dialog.getByText("Test tags")).toBeVisible();
    const csv = await dialog.getByRole("textbox", { name: "Tag CSV" }).inputValue();
    const rows = csv.trim().split("\n");
    expect(rows[0]).toBe("code,url");
    expect(rows).toHaveLength(3);
    const codes = rows.slice(1).map((row) => row.split(",")[0]!);

    const download = page.waitForEvent("download");
    await dialog.getByRole("button", { name: /Download CSV/ }).click();
    expect((await download).suggestedFilename()).toMatch(/^geo-tags-TG-\d+-TG-\d+-TEST\.csv$/);

    // Can't be dismissed until the admin confirms the file is saved.
    const close = dialog.getByRole("button", { name: "Done" });
    await expect(close).toBeDisabled();
    await page.keyboard.press("Escape");
    await expect(dialog).toBeVisible();
    await dialog.getByRole("checkbox", { name: "I have saved the file" }).check();
    await close.click();
    await expect(dialog).toBeHidden();

    // The new tags are listed as unassigned; revoke the first with a reason.
    await page.getByLabel("Search tags").fill(codes[0]!);
    await expect(page.getByRole("cell", { name: codes[0], exact: true })).toBeVisible();
    await page.getByRole("button", { name: `Actions for ${codes[0]}` }).click();
    await page.getByText("Revoke", { exact: true }).click();
    const revoke = page.getByRole("dialog");
    await revoke.getByLabel("Reason").fill("E2E: test tag discarded");
    await revoke.getByRole("button", { name: "Revoke tag" }).click();
    await expect(page.getByText(`Tag ${codes[0]} revoked`)).toBeVisible();
    await expect(page.getByRole("cell", { name: "Revoked" })).toBeVisible();
  });

  test("unsaved tag file: browser warns on reload; printout shows TG codes only", async ({
    page,
  }) => {
    await page.addInitScript(() => {
      window.print = () => undefined; // headless: don't open the print dialog
    });
    await page.goto(`${ADMIN_URL}/tags`);
    await signIn(page, ADMIN_EMAIL, ADMIN_PASSWORD);
    await page.getByRole("button", { name: /Create tags$/ }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("spinbutton").fill("2");
    await dialog.getByRole("button", { name: "Create tags" }).click();
    const csv = await dialog.getByRole("textbox", { name: "Tag CSV" }).inputValue();
    const [firstCode, firstUrl] = csv.trim().split("\n")[1]!.split(",");

    // Reload with an unsaved batch: the browser asks for confirmation; staying keeps the CSV.
    const warned = new Promise<string>((resolve) => {
      page.once("dialog", (d) => {
        resolve(d.type());
        void d.dismiss();
      });
    });
    await page.reload({ timeout: 3000 }).catch(() => undefined);
    expect(await warned).toBe("beforeunload");
    await expect(dialog.getByRole("textbox", { name: "Tag CSV" })).toHaveValue(csv);

    // Printed labels: only the TG codes (marked TEST), never URLs, and nothing else on the page.
    await dialog.getByRole("button", { name: /Print labels/ }).click();
    await page.emulateMedia({ media: "print" });
    const sheet = page.locator("#label-sheet");
    await expect(sheet).toBeVisible();
    await expect(sheet).toContainText(firstCode!);
    await expect(sheet).toContainText("TEST");
    expect(await sheet.innerHTML()).not.toContain(new URL(firstUrl!).pathname);
    await expect(page.locator("#root")).toBeHidden();
    await expect(page.locator(".ant-modal-root")).toBeHidden();
    await page.emulateMedia({ media: "screen" });

    await dialog.getByRole("checkbox", { name: "I have saved the file" }).check();
    await dialog.getByRole("button", { name: "Done" }).click();
    await expect(dialog).toBeHidden();
  });

  test("help: step-by-step guides with real screenshots, and the welcome tour", async ({
    page,
  }) => {
    await page.goto(`${ADMIN_URL}/login`);
    await signIn(page, ADMIN_EMAIL, ADMIN_PASSWORD);
    await page.getByRole("button", { name: /Help/ }).click();
    await page.getByText("Step-by-step guides").click();
    await expect(page.getByRole("heading", { name: "Help" })).toBeVisible();
    await page.getByText("Handle a location alert").click();
    const shots = page.locator("img.guide-shot");
    await expect(shots).toHaveCount(3);
    for (const img of await shots.all()) {
      await img.scrollIntoViewIfNeeded();
      await expect
        .poll(() => img.evaluate((el: HTMLImageElement) => el.naturalWidth))
        .toBeGreaterThan(0); // the picture really loads
    }

    // A first-time user (tours on, nothing seen yet) gets the welcome tour on the Overview.
    await page.evaluate(() => {
      localStorage.setItem("geo.tours.auto", "on");
      for (const key of Object.keys(localStorage))
        if (key.startsWith("geo.tours.seen.")) localStorage.removeItem(key);
    });
    await page.goto(`${ADMIN_URL}/`);
    await expect(page.getByText("Your numbers at a glance")).toBeVisible();
    await page.getByRole("button", { name: "Next" }).click();
    await expect(page.getByText("What needs attention")).toBeVisible();
    await page.getByRole("button", { name: "Close" }).click();
    await expect(page.getByText("What needs attention")).toBeHidden();
    await page.evaluate(() => {
      localStorage.setItem("geo.tours.auto", "off");
    });
  });

  test("security headers are on every kind of response (pages, files, API, errors)", async ({
    request,
  }) => {
    test.skip(NATIVE, GATEWAY_ONLY);
    const page = await request.get(`${ADMIN_URL}/`);
    const asset = /src="(\/assets\/[^"]+\.js)"/.exec(await page.text())?.[1];
    expect(asset).toBeTruthy();
    const responses = [
      page,
      await request.get(`${ADMIN_URL}${asset}`), // hashed file, long cache
      await request.get(`${ADMIN_URL}/api/v1/auth/me`), // API error (401)
      await request.get(`${ADMIN_URL}/api/v1/nope`), // API 404
      await request.get(`${ADMIN_URL}/consoles/deep/link`), // SPA route
      await request.get(`${FIELD_URL}/`),
    ];
    for (const res of responses) {
      const h = res.headers();
      const where = `${res.url()} (${res.status()})`;
      expect(h["content-security-policy"], where).toContain("frame-ancestors 'none'");
      expect(h["content-security-policy"], where).toContain("default-src 'self'");
      expect(h["x-content-type-options"], where).toBe("nosniff");
      expect(h["x-frame-options"], where).toBe("DENY");
      expect(h["referrer-policy"], where).toBe("no-referrer");
      expect(h["server"] ?? "", where).not.toMatch(/\d/); // no version number
      expect(h["strict-transport-security"], where).toBeUndefined(); // plain HTTP: no HSTS
    }
    expect(page.headers()["permissions-policy"]).toContain("camera=()");
  });
});
