import { expect, test } from "@playwright/test";

import { ADMIN_EMAIL, ADMIN_PASSWORD, ADMIN_URL } from "../e2e/env";
import { signIn } from "../e2e/helpers";
import { printGuide, shot } from "./shot";

// Screenshots for the dashboard's Help guides (apps/admin-web/src/pages/help/guides.ts).
test.describe.serial("admin guides", () => {
  test("all dashboard screenshots", async ({ page }) => {
    await page.goto(`${ADMIN_URL}/login`);
    await signIn(page, ADMIN_EMAIL, ADMIN_PASSWORD);
    await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();

    // Your daily check
    // Numbers loaded (a dash means still loading).
    await expect(page.getByRole("region", { name: "Consoles", exact: true })).not.toContainText(
      "–",
    );
    await shot(page, "admin-web", "admin-daily-1", page.locator('[data-tour="kpis"]'));
    await shot(page, "admin-web", "admin-daily-2", page.locator('[data-tour="attention"]'));
    await page.goto(`${ADMIN_URL}/alerts`);
    await expect(page.getByRole("heading", { name: "Alerts" })).toBeVisible();
    await expect(page.getByRole("row").nth(1)).toBeVisible();
    await shot(page, "admin-web", "admin-daily-3", page.locator('[data-tour="alert-filters"]'));

    // Handle a location alert: an open one, raised by an engineer's visit far from the console.
    await page.getByLabel("Filter by type").click();
    await page.getByTitle("Location", { exact: true }).click();
    const row = page.getByRole("row").nth(1);
    await row.getByRole("button", { name: "Location mismatch" }).click();
    const drawer = page.getByRole("dialog");
    await expect(drawer.getByRole("table", { name: "Record and visit" })).toBeVisible();
    await shot(page, "admin-web", "admin-alert-1", drawer.locator(".ant-drawer-body"));
    const map = drawer.locator(".alert-map");
    await expect(map.locator(".gm-style, .leaflet-container").first()).toBeVisible(); // either map
    await page.waitForTimeout(1500); // map tiles
    await shot(page, "admin-web", "admin-alert-2", map);
    const approve = drawer.getByRole("button", { name: "Approve relocation" });
    if (await approve.isVisible()) {
      await approve.click();
      const modal = page.getByRole("dialog").filter({ hasText: "Where the engineer stood" });
      await expect(modal).toBeVisible();
      await shot(page, "admin-web", "admin-alert-3", modal);
      await modal.getByRole("button", { name: "Cancel" }).click(); // only a picture: no decision
    } else {
      await shot(
        page,
        "admin-web",
        "admin-alert-3",
        drawer.getByRole("region", { name: "Actions" }),
      );
    }
    await page.keyboard.press("Escape");

    // Find a console and download data
    await page.goto(`${ADMIN_URL}/consoles?sort=-registered`);
    await expect(page.locator("tbody a.strong-link").first()).toBeVisible();
    await shot(page, "admin-web", "admin-find-1", page.getByLabel("Search consoles"));
    await page.goto(`${ADMIN_URL}/consoles?view=map`);
    const consolesMap = page.getByRole("region", {
      name: "Map of the consoles matching the filters",
    });
    await expect(consolesMap).toBeVisible();
    await page.waitForTimeout(1500);
    await shot(page, "admin-web", "admin-find-2", consolesMap);
    await page.goto(`${ADMIN_URL}/consoles?sort=-registered`);
    await page.locator("tbody a.strong-link").first().click();
    await expect(page.getByRole("region", { name: /^Map of console / })).toBeVisible();
    await page.waitForTimeout(1500);
    await shot(page, "admin-web", "admin-find-3");
    await page.goto(`${ADMIN_URL}/consoles`);
    await expect(page.locator("tbody a.strong-link").first()).toBeVisible();
    await shot(page, "admin-web", "admin-find-4", page.locator('[data-tour="export"]'));

    // Set up the system
    await page.goto(`${ADMIN_URL}/users`);
    await page.locator('[data-tour="add-user"]').click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await shot(page, "admin-web", "admin-setup-1", page.getByRole("dialog"));
    await page.keyboard.press("Escape");
    await page.goto(`${ADMIN_URL}/tags`);
    await shot(page, "admin-web", "admin-setup-2", page.locator('[data-tour="create-tags"]'));
    await page.goto(`${ADMIN_URL}/hospitals/import`);
    await expect(page.getByRole("heading", { name: "Import hospitals" })).toBeVisible();
    await shot(page, "admin-web", "admin-setup-3", page.locator(".ant-upload-drag"));
    await page.goto(`${ADMIN_URL}/settings`);
    await expect(page.getByLabel("Allowed distance")).toBeVisible();
    await shot(page, "admin-web", "admin-setup-4", page.locator(".settings-card").first());

    // Printable PDFs of every dashboard guide (pictures just taken).
    for (const id of ["daily-check", "handle-alert", "find-console", "setup"])
      await printGuide(page, `${ADMIN_URL}/help/${id}`, `admin-${id}`);
  });
});
