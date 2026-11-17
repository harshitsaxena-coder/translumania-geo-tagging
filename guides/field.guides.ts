import { expect, test, type Page } from "@playwright/test";

import { ADMIN_EMAIL, ADMIN_PASSWORD, FIELD_URL } from "../e2e/env";
import { apiLogin, signIn } from "../e2e/helpers";
import { printGuide, shot } from "./shot";

// Screenshots for the field app's Help guides (apps/field-web/src/pages/help/guides.ts).
// Accounts and test tags are created through the real API; names are readable in the pictures.
const PASSWORD = "Field-work-2026";
const sales = { email: "asha.sharma@example.com", name: "Asha Sharma", role: "SALES" };
const engineer = { email: "ravi.kumar@example.com", name: "Ravi Kumar", role: "ENGINEER" };
// A realistic, unique serial for the console registered here.
const SERIAL = `C${String(Date.now()).slice(-6)}`;
const AT_CONSOLE = { latitude: 18.5205, longitude: 73.8567, accuracy: 8 };

interface CreatedTag {
  code: string;
  url: string;
}

async function signOut(page: Page) {
  await page.goto(`${FIELD_URL}/`);
  await page.getByRole("button", { name: "Account" }).click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login$/);
}

test.describe.serial("field guides", () => {
  test("registration, verification and tag-not-working screenshots", async ({
    page,
    context,
    request,
  }) => {
    const token = await apiLogin(request, FIELD_URL, ADMIN_EMAIL, ADMIN_PASSWORD);
    const auth = { Origin: FIELD_URL, Authorization: `Bearer ${token}` };
    for (const user of [sales, engineer]) {
      const res = await request.post(`${FIELD_URL}/api/v1/users`, {
        headers: auth,
        data: { email: user.email, full_name: user.name, role: user.role, password: PASSWORD },
      });
      expect([201, 409]).toContain(res.status()); // 409: kept from an earlier run
    }
    const batch = await request.post(`${FIELD_URL}/api/v1/tags/batches`, {
      headers: auth,
      data: { count: 2 },
    });
    const [tag, spareTag] = ((await batch.json()) as { tags: CreatedTag[] }).tags;
    for (const hospital of [
      { name: "Jupiter Hospital", city: "Pune", lat: 18.5208, lng: 73.857 },
      { name: "Ruby Hall Clinic", city: "Pune", lat: 18.5312, lng: 73.8772 },
      { name: "Sahyadri Hospital", city: "Pune", lat: 18.5089, lng: 73.8286 },
    ]) {
      const res = await request.post(`${FIELD_URL}/api/v1/hospitals`, {
        headers: auth,
        data: hospital,
      });
      expect([201, 409]).toContain(res.status()); // already there from an earlier run: fine
    }
    const tagPath = new URL(tag!.url).pathname;

    // Console photos must be new each time: after the label step the camera shows a random
    // sharp scene (the label step uses Chromium's fake camera with a real label).
    await context.addInitScript(() => {
      const original = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
      navigator.mediaDevices.getUserMedia = (constraints) => {
        if (localStorage.getItem("guide.scene") !== "1") return original(constraints);
        const canvas = document.createElement("canvas");
        canvas.width = 1280;
        canvas.height = 960;
        const ctx = canvas.getContext("2d")!;
        ctx.fillStyle = "#e9edf2";
        ctx.fillRect(0, 0, 1280, 960);
        for (let i = 0; i < 160; i++) {
          const shade = 70 + Math.floor(Math.random() * 150);
          ctx.fillStyle = `rgb(${shade},${shade + 10},${shade + 20})`;
          ctx.fillRect(
            Math.random() * 1240,
            Math.random() * 920,
            40 + Math.random() * 120,
            30 + Math.random() * 90,
          );
        }
        let tick = 0;
        setInterval(() => {
          ctx.fillStyle = tick++ % 2 ? "#000" : "#fff";
          ctx.fillRect(0, 0, 1, 1);
        }, 100);
        return Promise.resolve(canvas.captureStream(10));
      };
    });
    await context.grantPermissions(["geolocation"], { origin: FIELD_URL });
    await context.setGeolocation(AT_CONSOLE);

    // ---------------------------------------------------------------- sales: register
    await page.goto(`${FIELD_URL}${tagPath}`);
    await signIn(page, sales.email, PASSWORD);
    const register = page.getByRole("button", { name: "Register this console" });
    await expect(register).toBeVisible();
    await shot(page, "field-web", "field-register-1", register);
    await register.click();
    const takeLabel = page.getByRole("button", { name: "Take label photo" });
    await expect(takeLabel).toBeVisible();
    await page.waitForTimeout(1500); // camera preview
    await shot(page, "field-web", "field-register-2", takeLabel);
    await takeLabel.click();
    await page.getByRole("button", { name: /Use (photo|anyway)/ }).click();
    const details = page.getByRole("heading", { name: "Check details" });
    const repeat = page.getByRole("button", { name: "Continue" });
    await expect(details.or(repeat).first()).toBeVisible({ timeout: 30_000 });
    if (!(await details.isVisible())) await repeat.click();
    await expect(details).toBeVisible();
    await page.getByLabel(/Serial number/).fill(SERIAL);
    await shot(page, "field-web", "field-register-3", page.getByLabel(/Serial number/));
    await page.getByRole("button", { name: "Continue" }).click();
    await page.getByLabel("Search").fill("Jupiter");
    const choice = page.getByRole("button", { name: /Jupiter Hospital/ }).first();
    await expect(choice).toBeVisible();
    await shot(page, "field-web", "field-register-4", choice);
    await choice.click();
    await page.getByLabel("Floor").fill("2");
    await page.getByLabel("Room").fill("Cath Lab 1");
    await page.getByText("Good", { exact: true }).click();
    await shot(page, "field-web", "field-register-5");
    // The console photo's camera opens next: from now on it shows a new scene (read when the
    // camera opens, so no reload, which could race the draft being saved).
    await page.evaluate(() => {
      localStorage.setItem("guide.scene", "1");
    });
    await page.getByRole("button", { name: "Continue" }).click();
    await page.getByRole("button", { name: "Take console photo" }).click();
    await page.getByRole("button", { name: /Use (photo|anyway)/ }).click();
    const review = page.getByRole("heading", { name: "Review" });
    const proceed = page.getByRole("button", { name: "Continue" });
    await expect(review.or(proceed).first()).toBeVisible({ timeout: 20_000 });
    if (!(await review.isVisible())) await proceed.click();
    await expect(page.getByText("Location found")).toBeVisible();
    await page.getByRole("button", { name: "Register console" }).click();
    await expect(page.getByRole("heading", { name: "Console registered" })).toBeVisible();
    await shot(page, "field-web", "field-register-6");
    await signOut(page);

    // ---------------------------------------------------------------- engineer: verify
    await signIn(page, engineer.email, PASSWORD);
    await expect(page.locator('[data-tour="tap"]')).toBeVisible();
    await shot(page, "field-web", "field-verify-1", page.locator('[data-tour="tap"]'));
    await page.goto(`${FIELD_URL}${tagPath}`);
    const start = page.getByRole("button", { name: "Start verification" });
    await expect(start).toBeVisible();
    await shot(page, "field-web", "field-verify-2", start);
    await start.click();
    await page.waitForFunction(() => {
      const video = document.querySelector("video");
      return !!video && video.readyState >= 2 && video.videoWidth > 0;
    });
    await shot(
      page,
      "field-web",
      "field-verify-3",
      page.getByRole("button", { name: "Take console photo" }),
    );
    await page.getByRole("button", { name: "Take console photo" }).click();
    await page.getByRole("button", { name: /Use (photo|anyway)/ }).click();
    await expect(page.getByRole("heading", { name: "Check details" })).toBeVisible({
      timeout: 20_000,
    });
    await page.getByText("Good", { exact: true }).click();
    await shot(page, "field-web", "field-verify-4");
    await page.getByRole("button", { name: "Continue" }).click();
    await expect(page.getByText("Location found")).toBeVisible();
    const submit = page.getByRole("button", { name: "Submit verification" });
    await shot(page, "field-web", "field-verify-5", submit);
    await submit.click();
    await expect(page.getByRole("heading", { name: "Verified" })).toBeVisible();
    await shot(page, "field-web", "field-verify-6");

    // A second visit from 2 km away: raises the location alert shown in the admin guide.
    await context.setGeolocation({ latitude: 18.5384, longitude: 73.8567, accuracy: 8 });
    await page.goto(`${FIELD_URL}${tagPath}`);
    await page.getByRole("button", { name: "Start verification" }).click();
    await page.waitForFunction(() => {
      const video = document.querySelector("video");
      return !!video && video.readyState >= 2 && video.videoWidth > 0;
    });
    await page.getByRole("button", { name: "Take console photo" }).click();
    await page.getByRole("button", { name: /Use (photo|anyway)/ }).click();
    await expect(page.getByRole("heading", { name: "Check details" })).toBeVisible({
      timeout: 20_000,
    });
    await page.getByText("Good", { exact: true }).click();
    await page.getByRole("button", { name: "Continue" }).click();
    await page.getByRole("button", { name: "Submit verification" }).click();
    await expect(page.getByRole("heading", { name: "Exception" })).toBeVisible();
    await context.setGeolocation(AT_CONSOLE);

    // ---------------------------------------------------------------- tag not working
    await page.goto(`${FIELD_URL}/scan`);
    await expect(page.getByRole("heading", { name: "Tag not working" })).toBeVisible();
    await shot(
      page,
      "field-web",
      "field-scan-1",
      page.getByRole("region", { name: "Try the tag again" }),
    );
    await page.evaluate(() => {
      localStorage.removeItem("guide.scene"); // the label camera again
    });
    await page.getByRole("button", { name: "Scan the console label" }).click();
    const takeScan = page.getByRole("button", { name: "Take label photo" });
    await expect(takeScan).toBeVisible();
    await page.waitForTimeout(1500);
    await shot(page, "field-web", "field-scan-2", takeScan);

    // Typing the printed code (E10-5).
    await page.goto(`${FIELD_URL}/code`);
    await page.getByLabel("Tag code").fill(spareTag!.code);
    await shot(page, "field-web", "field-code-1", page.getByLabel("Tag code"));

    // Printable PDFs (each guide is shown to its role).
    for (const id of ["verify", "tag-not-working"])
      await printGuide(page, `${FIELD_URL}/help/${id}`, `engineer-${id}`);
    await signOut(page);
    await signIn(page, sales.email, PASSWORD);
    await printGuide(page, `${FIELD_URL}/help/register`, "sales-register");

    // Sales: typed code, registering without a tag, fitting a tag later (E10-5, E10-6).
    await page.goto(`${FIELD_URL}/code`);
    await page.getByLabel("Tag code").fill(spareTag!.code);
    await shot(page, "field-web", "field-code-2", page.getByLabel("Tag code"));
    await shot(
      page,
      "field-web",
      "field-code-3",
      page.getByRole("link", { name: /No tag, or the code/ }),
    );
    await page.goto(`${FIELD_URL}${new URL(spareTag!.url).pathname}`);
    await shot(page, "field-web", "field-fit-1", page.getByRole("link", { name: /Fit this tag/ }));
    await printGuide(page, `${FIELD_URL}/help/tag-not-working-sales`, "sales-tag-not-working");
  });
});
