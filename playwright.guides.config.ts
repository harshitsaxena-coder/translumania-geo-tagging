import path from "node:path";

import { defineConfig, devices } from "@playwright/test";

/**
 * `make guides` (E12-17): drives the real apps and saves the screenshots used by the Help pages
 * (saved in each app's public/help folder), then prints each guide to PDF (docs/guides/). Uses the same
 * environment as the e2e tests (E2E_ADMIN_URL, E2E_FIELD_URL, E2E_ADMIN_EMAIL, E2E_ADMIN_PASSWORD).
 */
const fakeCamera = [
  "--use-fake-ui-for-media-stream",
  "--use-fake-device-for-media-stream",
  `--use-file-for-fake-video-capture=${path.resolve("e2e/fixtures/label-53941.y4m")}`,
];

export default defineConfig({
  testDir: "guides",
  testMatch: /.*\.guides\.ts/,
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  timeout: 180_000,
  use: { trace: "off", screenshot: "only-on-failure" },
  projects: [
    {
      // After the field guides: their second verification (from 2 km away) raises the location
      // alert the "Handle a location alert" guide shows.
      name: "admin",
      testMatch: /admin\.guides\.ts/,
      dependencies: ["field"],
      use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 800 } },
    },
    {
      name: "field",
      testMatch: /field\.guides\.ts/,
      use: {
        ...devices["Pixel 7"],
        deviceScaleFactor: 1.5,
        launchOptions: { args: fakeCamera },
      },
    },
  ],
});
