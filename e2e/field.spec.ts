import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

import { ADMIN_EMAIL, ADMIN_PASSWORD, FIELD_URL, GATEWAY_ONLY, NATIVE, runId } from "./env";
import { apiLogin, signIn as signInAs } from "./helpers";

const engineerEmail = `e2e.field.${runId}@example.com`;
const salesEmail = `e2e.sales.${runId}@example.com`;
const fieldPassword = "Field-work-2026";

interface CreatedTag {
  id: string;
  code: string;
  url: string;
}

/** Path part of a tag URL (works whatever GEO_TAG_BASE_URL the stack uses). */
const tagPath = (tag: CreatedTag) => new URL(tag.url).pathname;

let adminAuth: Record<string, string>;
let tags: CreatedTag[] = [];

async function signIn(page: Page, email: string) {
  await signInAs(page, email, fieldPassword);
}

async function createUser(request: APIRequestContext, email: string, role: string) {
  const created = await request.post(`${FIELD_URL}/api/v1/users`, {
    headers: adminAuth,
    data: { email, full_name: `E2E ${role}`, role, password: fieldPassword },
  });
  expect(created.status()).toBe(201);
}

/** Registration steps 1-5 (label photo → console photo), up to the Review screen. */
async function registrationSteps(page: Page, serial: string) {
  // 1. Label photo: Chromium's fake camera shows the real label of console 53941.
  await page.getByRole("button", { name: "Take label photo" }).click();
  await page.getByRole("button", { name: /Use (photo|anyway)/ }).click();

  // 2. Read by the real vision service: barcode serial, REF and date from OCR. Later test runs
  // upload the same camera frame again, so the label photo is flagged as a repeat: continue.
  const details = page.getByRole("heading", { name: "Check details" });
  const repeatPhoto = page.getByRole("button", { name: "Continue" });
  await expect(details.or(repeatPhoto)).toBeVisible({ timeout: 30_000 });
  if (await repeatPhoto.isVisible()) {
    await expect(page.getByText("Serial 53941 read from the label.")).toBeVisible();
    await repeatPhoto.click();
  }
  await expect(details).toBeVisible();
  const serialField = page.getByLabel(/Serial number/);
  await expect(serialField).toHaveValue("53941");
  await expect(page.getByLabel(/Model \(REF\)/)).toHaveValue("825Dx");
  await expect(page.getByLabel(/Manufacturing date/)).toHaveValue("2024-08-01");
  // A unique serial so the test can run again (the label always shows 53941).
  await serialField.fill(serial);
  await expect(page.getByText("Edited")).toBeVisible();
  await page.getByRole("button", { name: "Continue" }).click();

  // 3. Hospital: nearest first; search by name, as a person would once many hospitals are close.
  await page.getByLabel("Search").fill(runId);
  await page.getByRole("button", { name: new RegExp(`E2E Hospital ${runId}`) }).click();

  // 4. Where.
  await page.getByLabel("Floor").fill("2");
  await page.getByLabel("Room").fill("Cath Lab 1");
  await page.getByText("Good", { exact: true }).click();
  await page.getByRole("button", { name: "Continue" }).click();

  // 5. Console photo (same fake camera frame, so it is flagged as a repeat photo).
  await page.getByRole("button", { name: "Take console photo" }).click();
  await page.getByRole("button", { name: /Use (photo|anyway)/ }).click();
  const reviewHeading = page.getByRole("heading", { name: "Review" });
  const continueButton = page.getByRole("button", { name: "Continue" });
  await expect(reviewHeading.or(continueButton)).toBeVisible({ timeout: 20_000 });
  if (await continueButton.isVisible()) await continueButton.click();
}

test.describe.serial("field app (mobile)", () => {
  // Self-contained: users and (test) tags are created through the real API.
  test.beforeAll(async ({ request }) => {
    const access_token = await apiLogin(request, FIELD_URL, ADMIN_EMAIL, ADMIN_PASSWORD);
    adminAuth = { Origin: FIELD_URL, Authorization: `Bearer ${access_token}` };
    await createUser(request, engineerEmail, "ENGINEER");
    await createUser(request, salesEmail, "SALES");

    const batch = await request.post(`${FIELD_URL}/api/v1/tags/batches`, {
      headers: adminAuth,
      data: { count: 5 },
    });
    expect(batch.status()).toBe(201);
    const body = (await batch.json()) as { test_tags: boolean; tags: CreatedTag[] };
    expect(body.test_tags).toBe(true); // never a production tag
    tags = body.tags;

    // A hospital near the phone's (fake) position, for the registration test.
    const hospital = await request.post(`${FIELD_URL}/api/v1/hospitals`, {
      headers: adminAuth,
      data: { name: `E2E Hospital ${runId}`, city: "Pune", lat: 18.531, lng: 73.877 },
    });
    expect(hospital.status()).toBe(201);
  });

  test("an NFC tap while signed out resumes the tag after sign-in", async ({ page }) => {
    const path = tagPath(tags[0]!);
    await page.goto(`${FIELD_URL}${path}`);
    await expect(page.getByText("Sign in to continue with the tag you tapped.")).toBeVisible();
    await signIn(page, engineerEmail);

    await expect(page).toHaveURL(new RegExp(`${path}$`));
    // An engineer can't use a tag that sales hasn't registered yet.
    await expect(page.getByRole("heading", { name: "Not registered yet" })).toBeVisible();

    // Touch targets meet the 48px minimum on the primary action.
    await page.getByRole("link", { name: "Back to home" }).click();
    await expect(page.getByRole("heading", { name: "Hello, E2E" })).toBeVisible();
    for (const name of ["Account", "Sign out"]) {
      const button = page.getByRole("button", { name });
      if (name === "Account") await button.click(); // sign out lives in the account menu
      const box = await button.boundingBox();
      expect(box?.height ?? 0).toBeGreaterThanOrEqual(48);
    }
    await page.keyboard.press("Escape");
    await expect(page.getByRole("button", { name: "Sign out" })).toBeHidden();

    // Stays signed in across reloads (field staff should not re-enter passwords per tap).
    await page.reload();
    await expect(page.getByRole("heading", { name: "Hello, E2E" })).toBeVisible();
  });

  test("sales tapping a new tag is sent to registration", async ({ page }) => {
    const tag = tags[1]!;
    await page.goto(`${FIELD_URL}${tagPath(tag)}`);
    await signIn(page, salesEmail);
    await expect(page.getByRole("heading", { name: `New tag ${tag.code}` })).toBeVisible();
    const register = page.getByRole("button", { name: "Register this console" });
    expect((await register.boundingBox())?.height ?? 0).toBeGreaterThanOrEqual(48);
    await register.click();
    await expect(page).toHaveURL(new RegExp(`${tagPath(tag)}/register$`));
    await expect(page.getByRole("heading", { name: "Label photo" })).toBeVisible();
    await expect(page.getByText("Step 1 of 6")).toBeVisible();
  });

  test("a revoked tag tells staff it is no longer in use", async ({ page, request }) => {
    const tag = tags[2]!;
    const revoked = await request.post(`${FIELD_URL}/api/v1/tags/${tag.id}/revoke`, {
      headers: adminAuth,
      data: { reason: "E2E: lost tag" },
    });
    expect(revoked.ok()).toBe(true);
    await page.goto(`${FIELD_URL}${tagPath(tag)}`);
    await signIn(page, engineerEmail);
    await expect(page.getByRole("heading", { name: "Tag no longer in use" })).toBeVisible();
  });

  test("an unknown tag is reported clearly", async ({ page }) => {
    await page.goto(`${FIELD_URL}/t/UnknownUnknownUnknown0`);
    await signIn(page, engineerEmail);
    await expect(page.getByRole("heading", { name: "Tag not recognised" })).toBeVisible();
  });

  test("no signal on opening keeps the session and recovers", async ({ page }) => {
    const path = tagPath(tags[0]!);
    await page.goto(`${FIELD_URL}/login`);
    await signIn(page, engineerEmail);
    await expect(page.getByRole("heading", { name: "Hello, E2E" })).toBeVisible();

    // The API becomes unreachable (hospital basement) and the engineer taps a tag.
    await page.route("**/api/**", (route) => route.abort("internetdisconnected"));
    await page.goto(`${FIELD_URL}${path}`);
    await expect(page.getByRole("heading", { name: "No connection" })).toBeVisible();
    await expect(page).toHaveURL(new RegExp(`${path}$`)); // not bounced to /login

    await page.unroute("**/api/**");
    await page.getByRole("button", { name: "Try again" }).click();
    await expect(page.getByRole("heading", { name: "Not registered yet" })).toBeVisible();
  });

  test("'keep me signed in' off gives a browser-session cookie", async ({ page, context }) => {
    await page.goto(`${FIELD_URL}/login`);
    await page.getByRole("checkbox", { name: "Keep me signed in on this phone" }).uncheck();
    await signIn(page, engineerEmail);
    await expect(page.getByRole("heading", { name: "Hello, E2E" })).toBeVisible();

    const refresh = (await context.cookies()).find((c) => c.name === "geo_refresh");
    expect(refresh?.httpOnly).toBe(true);
    expect(refresh?.expires).toBe(-1); // session cookie: gone when the browser closes
  });

  test("device check: GPS, live label scan, photo capture and upload", async ({
    page,
    context,
  }) => {
    // Phone at a hospital in Pune; Chromium's fake camera shows the real label of console 53941.
    await context.grantPermissions(["geolocation"], { origin: FIELD_URL });
    await context.setGeolocation({ latitude: 18.5204, longitude: 73.8567, accuracy: 10 });
    await page.goto(`${FIELD_URL}/login`);
    await signIn(page, engineerEmail);
    await page.getByRole("link", { name: "Check camera & GPS" }).click();

    await expect(page.getByText("Location found")).toBeVisible();
    await expect(page.getByText("accurate to about 10 m")).toBeVisible();

    // The DataMatrix is decoded live, in the browser, from the camera stream.
    await expect(page.getByText("Serial read from barcode:")).toContainText("53941", {
      timeout: 20_000,
    });

    await page.getByRole("button", { name: "Take a test photo" }).click();
    await expect(page.getByRole("img", { name: "Captured photo" })).toBeVisible();
    await expect(page.getByText("The photo looks blurry")).toHaveCount(0);
    await page.getByRole("button", { name: "Use photo" }).click();

    const testPhoto = page.getByRole("region", { name: "Test photo" });
    await expect(testPhoto).toContainText("(good)");
    await expect(testPhoto).toContainText("Serial from barcode: 53941");

    // Real pipeline: slot → PUT to object storage → server checks (quality + duplicates).
    await page.getByRole("button", { name: "Test upload" }).click();
    const outcome = testPhoto.getByRole("status").last();
    // First run: passes; later runs upload the identical camera frame, so the duplicate rule
    // (correctly) flags it. Either proves the whole upload path works.
    await expect(outcome).toHaveText(/Upload works|already uploaded/, { timeout: 20_000 });
    await expect(outcome).not.toContainText("blurry");
  });

  test("sales registers a console: label photo → details → hospital → photo → done", async ({
    page,
    context,
  }) => {
    const tag = tags[3]!;
    const serial = `E2E${runId}`.toUpperCase();
    await context.grantPermissions(["geolocation"], { origin: FIELD_URL });
    await context.setGeolocation({ latitude: 18.5204, longitude: 73.8567, accuracy: 12 });
    await page.goto(`${FIELD_URL}${tagPath(tag)}`);
    await signIn(page, salesEmail);
    await page.getByRole("button", { name: "Register this console" }).click();

    await registrationSteps(page, serial);

    // 6. Review and register.
    await expect(page.getByText("Location found")).toBeVisible();
    await page.getByRole("button", { name: "Register console" }).click();
    await expect(page.getByRole("heading", { name: "Console registered" })).toBeVisible();
    const registered = page.getByRole("region", { name: "Registered console" });
    await expect(registered).toContainText(serial);
    await expect(registered).toContainText(`E2E Hospital ${runId}, Pune`);
    await expect(page.getByText(/changed the serial number/)).toBeVisible();

    // The tag now opens the console for a service engineer.
    await page.getByRole("link", { name: "Done" }).click();
    await page.getByRole("button", { name: "Account" }).click();
    await page.getByRole("button", { name: "Sign out" }).click();
    await page.goto(`${FIELD_URL}${tagPath(tag)}`);
    await signIn(page, engineerEmail);
    await expect(page.getByRole("heading", { name: "Verify console" })).toBeVisible();
    await expect(page.getByText(serial, { exact: true })).toBeVisible();
  });

  test("engineer verifies on site → Verified; from 2 km away → Exception", async ({
    page,
    context,
    request,
  }) => {
    // An optional extra question set by the admin (E12-15) is asked and its answer saved.
    const question = `E2E question ${runId}`;
    const before = (await (
      await request.get(`${FIELD_URL}/api/v1/settings`, { headers: adminAuth })
    ).json()) as { extra_fields: { fields: unknown[] } };
    const setQuestions = async (fields: unknown[]) => {
      const res = await request.put(`${FIELD_URL}/api/v1/settings`, {
        headers: adminAuth,
        data: { extra_fields: { fields } },
      });
      expect(res.status()).toBe(200);
    };
    await setQuestions([
      { key: `e2e_${runId}`, label: question, type: "yes_no", where: "verification" },
    ]);
    const tag = tags[3]!; // registered by the previous test at 18.5204, 73.8567
    // Every photo must be new (photos are checked against all earlier uploads), but the fake
    // camera repeats one frame. Here only, the camera shows a random sharp scene per page load;
    // upload, vision quality checks and the rules all run for real.
    await context.addInitScript(() => {
      const canvas = document.createElement("canvas");
      canvas.width = 1280;
      canvas.height = 960;
      const ctx = canvas.getContext("2d")!;
      // A dense grid of random shades with dark text in every cell: many hard edges (always
      // sharp for the blur check) and different on every load (never a duplicate photo).
      const cols = 16;
      const rows = 12;
      const w = canvas.width / cols;
      const h = canvas.height / rows;
      ctx.font = "bold 26px sans-serif";
      for (let r = 0; r < rows; r++) {
        for (let c = 0; c < cols; c++) {
          const shade = () => 90 + Math.floor(Math.random() * 150);
          ctx.fillStyle = `rgb(${shade()},${shade()},${shade()})`;
          ctx.fillRect(c * w, r * h, w, h);
          ctx.fillStyle = "#111";
          ctx.fillText(Math.random().toString(36).slice(2, 5), c * w + 8, r * h + h / 2 + 9);
        }
      }
      let tick = 0;
      setInterval(() => {
        // Keep frames flowing so the video element always has a current picture.
        ctx.fillStyle = tick++ % 2 ? "#000" : "#fff";
        ctx.fillRect(0, 0, 1, 1);
      }, 100);
      // A new stream per request, like a real camera: the app stops the tracks when it closes the
      // camera (twice in React's development mode), so a shared stream would go black.
      navigator.mediaDevices.getUserMedia = () => Promise.resolve(canvas.captureStream(10));
    });
    await context.grantPermissions(["geolocation"], { origin: FIELD_URL });

    const verify = async () => {
      await page.goto(`${FIELD_URL}${tagPath(tag)}`);
      await page.getByRole("button", { name: "Start verification" }).click();
      // Take the photo only once the camera preview shows a picture (not the black first frame).
      await page.waitForFunction(() => {
        const video = document.querySelector("video");
        return !!video && video.readyState >= 2 && video.videoWidth > 0;
      });
      await page.getByRole("button", { name: "Take console photo" }).click();
      await page.getByRole("button", { name: /Use (photo|anyway)/ }).click();
      // A clean photo moves on by itself; the details come from the console's record.
      await expect(page.getByRole("heading", { name: "Check details" })).toBeVisible({
        timeout: 20_000,
      });
      await expect(page.getByLabel(/^Floor/)).toHaveValue("2");
      await expect(page.getByLabel(/^Room/)).toHaveValue("Cath Lab 1");
      await page.getByText("Good", { exact: true }).click();
      const answer = page.getByRole("group", { name: `${question} (optional)` });
      await answer.getByText("Yes", { exact: true }).click();
      await expect(answer.getByLabel("Yes")).toBeChecked();
      await page.getByRole("button", { name: "Continue" }).click();
      await expect(page.getByText("Location found")).toBeVisible();
      await page.getByRole("button", { name: "Submit verification" }).click();
    };

    // 1. At the console: everything matches.
    await context.setGeolocation({ latitude: 18.5205, longitude: 73.8567, accuracy: 8 });
    await page.goto(`${FIELD_URL}/login`);
    await signIn(page, engineerEmail);
    await verify();
    await expect(page.getByRole("heading", { name: "Verified" })).toBeVisible();
    await expect(page.getByText(/where it should be/)).toBeVisible();

    // 2. Two kilometres north: the geo-fence says so in plain language.
    await context.setGeolocation({ latitude: 18.5384, longitude: 73.8567, accuracy: 8 });
    await verify();
    await expect(page.getByRole("heading", { name: "Exception" })).toBeVisible();
    await expect(
      page.getByText("You are 2.0 km from where this console was registered (allowed 100 m)."),
    ).toBeVisible();

    // The answers are stored with the visits, labelled for the dashboard.
    const recent = (await (
      await request.get(`${FIELD_URL}/api/v1/visits?type=VERIFICATION&limit=5`, {
        headers: adminAuth,
      })
    ).json()) as { items: { extra: { label: string; value: unknown }[] }[] };
    expect(recent.items[0]!.extra).toEqual([
      expect.objectContaining({ label: question, value: true }),
    ]);
    await setQuestions(before.extra_fields.fields);
  });

  test("tag not working: label read on the server, then the console chosen nearby", async ({
    page,
    context,
  }) => {
    const serial = `E2E${runId}`.toUpperCase(); // registered by the sales test at 18.5204, 73.8567
    // Label step = Chromium's fake camera (the real label of console 53941, which is never
    // registered on the stack); after it the test switches to a unique sharp scene, so the console
    // photo is new. (A flag, not a call count: React's development mode opens a camera twice.)
    await context.addInitScript(() => {
      const original = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
      navigator.mediaDevices.getUserMedia = (constraints) => {
        if (!(window as Window & { e2eScene?: boolean }).e2eScene) return original(constraints);
        const canvas = document.createElement("canvas");
        canvas.width = 1280;
        canvas.height = 960;
        const ctx = canvas.getContext("2d")!;
        ctx.font = "bold 26px sans-serif";
        for (let r = 0; r < 12; r++) {
          for (let c = 0; c < 16; c++) {
            const shade = () => 90 + Math.floor(Math.random() * 150);
            ctx.fillStyle = `rgb(${shade()},${shade()},${shade()})`;
            ctx.fillRect(c * 80, r * 80, 80, 80);
            ctx.fillStyle = "#111";
            ctx.fillText(Math.random().toString(36).slice(2, 5), c * 80 + 8, r * 80 + 49);
          }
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
    await context.setGeolocation({ latitude: 18.5205, longitude: 73.8567, accuracy: 8 });
    await page.goto(`${FIELD_URL}/scan`);
    await signIn(page, engineerEmail);
    await expect(page.getByRole("heading", { name: "Tag not working" })).toBeVisible();

    // 1. Label photo, read by the real vision service on the server.
    await page.getByRole("button", { name: "Scan the console label" }).click();
    await page.getByRole("button", { name: "Take label photo" }).click();
    await page.getByRole("button", { name: /Use (photo|anyway)/ }).click();
    await expect(page.getByRole("alert")).toContainText(
      "No console with serial 53941 is registered",
      { timeout: 30_000 },
    );

    // 2. Last resort: the console from the nearby list, with a reason.
    await page.evaluate(() => {
      (window as Window & { e2eScene?: boolean }).e2eScene = true; // console photo: unique scene
    });
    await page.getByRole("button", { name: "Choose nearby" }).click();
    await page.getByRole("button", { name: new RegExp(serial) }).click();
    await page.getByText("Tag damaged", { exact: true }).click();
    await page.getByRole("button", { name: "Verify the chosen console" }).click();

    // 3. The usual verification, flagged for the administrator.
    await expect(page.getByText(`Verify console · ${serial} (chosen nearby)`)).toBeVisible();
    await page.getByRole("button", { name: "Take console photo" }).click();
    await page.getByRole("button", { name: /Use (photo|anyway)/ }).click();
    await expect(page.getByRole("heading", { name: "Check details" })).toBeVisible({
      timeout: 20_000,
    });
    await page.getByText("Good", { exact: true }).click();
    await page.getByRole("button", { name: "Continue" }).click();
    await expect(page.getByText("Location found")).toBeVisible();
    await page.getByRole("button", { name: "Submit verification" }).click();
    await expect(page.getByRole("heading", { name: "Needs review" })).toBeVisible();
    await expect(
      page.getByText(
        "The console was chosen from the nearby list (Tag damaged). An administrator will confirm it.",
      ),
    ).toBeVisible();
  });

  test("no working tag: register without one, fit a new tag, verify by its typed code", async ({
    page,
    context,
  }) => {
    const spare = tags[4]!;
    const serial = `E2EN${runId}`.toUpperCase();
    await context.grantPermissions(["geolocation"], { origin: FIELD_URL });
    await context.setGeolocation({ latitude: 18.5204, longitude: 73.8567, accuracy: 12 });

    // Sales: Home → Tag not working? → register without a tag.
    await page.goto(`${FIELD_URL}/`);
    await signIn(page, salesEmail);
    await page.getByRole("link", { name: /Tag not working\?/ }).click();
    await page.getByRole("link", { name: /No tag, or the code/ }).click();
    await expect(page.getByText("Register console · no tag")).toBeVisible();
    await registrationSteps(page, serial);
    await expect(page.getByText("Location found")).toBeVisible();
    const register = page.getByRole("button", { name: "Register console" });
    await expect(register).toBeDisabled(); // a reason is required
    await page.getByText("Tag missing", { exact: true }).click();
    await register.click();
    await expect(page.getByRole("heading", { name: "Console registered" })).toBeVisible();
    await expect(page.getByText("No tag yet")).toBeVisible();

    // Later: a new tag is stuck on, tapped, and fitted to that console.
    await page.goto(`${FIELD_URL}${tagPath(spare)}`);
    await page.getByRole("link", { name: /Fit this tag/ }).click();
    await page.getByRole("button", { name: new RegExp(serial) }).click();
    await page.getByRole("button", { name: `Fit tag to ${serial}` }).click();
    await expect(page.getByRole("heading", { name: "Tag fitted" })).toBeVisible();

    // An engineer whose phone can't read it types the printed code instead.
    await page.goto(`${FIELD_URL}/`);
    await page.getByRole("button", { name: "Account" }).click();
    await page.getByRole("button", { name: "Sign out" }).click();
    await page.goto(`${FIELD_URL}/scan`);
    await signIn(page, engineerEmail);
    await page.getByRole("link", { name: "Type the tag code" }).click();
    await page.getByLabel("Tag code").fill(spare.code.toLowerCase());
    await page.getByRole("button", { name: "Find the tag" }).click();
    await expect(page.getByText(serial, { exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Start verification" }).click();
    await expect(page.getByText(`Verify console · tag ${spare.code} (typed)`)).toBeVisible();
    await page.getByRole("button", { name: "Take console photo" }).click();
    await page.getByRole("button", { name: /Use (photo|anyway)/ }).click();
    const details = page.getByRole("heading", { name: "Check details" });
    const repeat = page.getByRole("button", { name: "Continue" });
    await expect(details.or(repeat)).toBeVisible({ timeout: 20_000 });
    if (!(await details.isVisible())) await repeat.click();
    await page.getByText("Good", { exact: true }).click();
    await page.getByRole("button", { name: "Continue" }).click();
    await page.getByRole("button", { name: "Submit verification" }).click();
    // Always reviewed (the fake camera repeats a frame, so the photo can make it an exception).
    await expect(page.getByRole("heading", { name: /Needs review|Exception/ })).toBeVisible();
    await expect(page.getByText(/code was typed/)).toBeVisible();
  });

  test("console lookups are rate limited at the gateway", async ({ request }) => {
    test.skip(NATIVE, GATEWAY_ONLY);
    const access_token = await apiLogin(request, FIELD_URL, engineerEmail, fieldPassword);
    const headers = { Origin: FIELD_URL, Authorization: `Bearer ${access_token}` };
    const statuses: number[] = [];
    for (let i = 0; i < 15; i++) {
      const res = await request.get(`${FIELD_URL}/api/v1/consoles/by-serial/NOPE${i}`, { headers });
      statuses.push(res.status());
    }
    expect(statuses[0]).toBe(404); // unknown serial
    expect(statuses).toContain(429); // burst of 10 used up
  });

  test("engineers get their step-by-step guides with real screenshots", async ({ page }) => {
    await page.goto(`${FIELD_URL}/login`);
    await signIn(page, engineerEmail);
    await page.getByRole("button", { name: "Account" }).click();
    await page.getByRole("link", { name: "Step-by-step guides" }).click();
    await expect(page.getByText("Verify a console")).toBeVisible();
    await expect(page.getByText("Register a new console")).toHaveCount(0); // sales only
    await page.getByText("Verify a console").click();
    const shots = page.locator("img.guide-shot");
    await expect(shots).toHaveCount(6);
    const first = shots.first();
    await expect
      .poll(() => first.evaluate((el: HTMLImageElement) => el.naturalWidth))
      .toBeGreaterThan(0);
  });

  test("admin accounts are redirected to the dashboard", async ({ page }) => {
    await page.goto(`${FIELD_URL}/login`);
    await signInAs(page, ADMIN_EMAIL, ADMIN_PASSWORD);
    await expect(page.getByRole("heading", { name: "Use the admin dashboard" })).toBeVisible();
  });

  test("field app grants camera and location only to itself", async ({ request }) => {
    test.skip(NATIVE, GATEWAY_ONLY);
    const res = await request.get(`${FIELD_URL}/`);
    expect(res.headers()["permissions-policy"]).toContain("camera=(self)");
    expect(res.headers()["permissions-policy"]).toContain("geolocation=(self)");
  });
});
