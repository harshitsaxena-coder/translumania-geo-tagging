import path from "node:path";

import { defineConfig, devices } from "@playwright/test";

/**
 * Browser end-to-end tests against a running stack (`make up`).
 *   E2E_ADMIN_URL / E2E_FIELD_URL   default http://localhost:8080 / :8081
 *   E2E_ADMIN_EMAIL / E2E_ADMIN_PASSWORD   an existing admin account
 *   PW_CHROMIUM_PATH   optional custom Chromium binary
 */
const executablePath = process.env.PW_CHROMIUM_PATH;
// Field tests use Chromium's fake camera, fed with a real console label photo (raw video
// frames: Y4M), so the live barcode scanner and photo capture run exactly as on a phone.
const fakeCamera = [
  "--use-fake-ui-for-media-stream",
  "--use-fake-device-for-media-stream",
  `--use-file-for-fake-video-capture=${path.resolve("e2e/fixtures/label-53941.y4m")}`,
];

export default defineConfig({
  testDir: "e2e",
  fullyParallel: false, // shared accounts and the login rate limit make serial runs deterministic
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: [["list"]],
  timeout: 60_000,
  use: {
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    launchOptions: executablePath ? { executablePath } : {},
  },
  projects: [
    { name: "admin-desktop", testMatch: /admin\.spec\.ts/, use: { ...devices["Desktop Chrome"] } },
    {
      name: "field-mobile",
      testMatch: /field\.spec\.ts/,
      use: {
        ...devices["Pixel 7"],
        launchOptions: { ...(executablePath ? { executablePath } : {}), args: fakeCamera },
      },
    },
    {
      // Alerts are raised by the field tests' visits, so this runs after them.
      name: "admin-alerts",
      testMatch: /alerts\.spec\.ts/,
      dependencies: ["field-mobile"],
      use: { ...devices["Desktop Chrome"] },
    },
  ],
});
