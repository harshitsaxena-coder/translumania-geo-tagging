import { expect, type APIRequestContext, type Page } from "@playwright/test";

/**
 * The gateway limits sign-ins to 10/min per IP (burst 5), and the whole suite runs from one IP.
 * When a sign-in hits that limit, wait for the limiter to refill and try again, so tests stay
 * honest (they really sign in) without being flaky against the real gateway.
 */
const RETRIES = 8;
const WAIT_MS = 7_000; // one token refills every 6 s at 10/min

export async function signIn(page: Page, email: string, password: string): Promise<void> {
  // The user's own "show tours automatically" switch: tests drive the screens without the tour
  // (the tour itself has its own tests).
  await page.evaluate(() => {
    localStorage.setItem("geo.tours.auto", "off");
  });
  for (let attempt = 0; attempt < RETRIES; attempt++) {
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill(password);
    // Never wait forever for a sign-in answer (see the note below): retry instead.
    const response = page
      .waitForResponse((r) => r.url().endsWith("/api/v1/auth/login"), { timeout: 15_000 })
      .catch(() => null);
    await page.getByRole("button", { name: /^sign in$/i }).click();
    const res = await response;
    if (!res) {
      // E14-5: under heavy memory pressure a sign-in after a 429 once stayed "loading". Fixed in
      // the app (JSON 429 + a 20 s limit covering the whole response); if it ever recurs, record
      // the button's state (never the password) to diagnose it.
      const button = page.locator("form button[type=submit]");
      const state = await button.getAttribute("class", { timeout: 1_000 }).catch(() => "?");
      console.warn(`signIn: no response on attempt ${attempt + 1}; submit button class: ${state}`);
    }
    if (res && res.status() !== 429) return;
    await page.waitForTimeout(res ? WAIT_MS : 1_000);
  }
  throw new Error("Sign-in kept hitting the gateway rate limit");
}

export async function apiLogin(
  request: APIRequestContext,
  baseUrl: string,
  email: string,
  password: string,
): Promise<string> {
  for (let attempt = 0; attempt < RETRIES; attempt++) {
    const res = await request.post(`${baseUrl}/api/v1/auth/login`, {
      headers: { Origin: baseUrl },
      data: { email, password },
    });
    if (res.status() !== 429) {
      expect(res.ok()).toBe(true);
      return ((await res.json()) as { access_token: string }).access_token;
    }
    await new Promise((resolve) => setTimeout(resolve, WAIT_MS));
  }
  throw new Error("API login kept hitting the gateway rate limit");
}
