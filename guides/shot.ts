import path from "node:path";

import type { Locator, Page } from "@playwright/test";

/**
 * Saves a Help screenshot as apps/<app>/public/help/<name>.jpg, outlining `focus` (the element
 * the step is about) in amber while the picture is taken.
 */
export async function shot(
  page: Page,
  app: "admin-web" | "field-web",
  name: string,
  focus?: Locator,
): Promise<void> {
  if (focus) {
    await focus.first().scrollIntoViewIfNeeded();
    await focus.first().evaluate((el) => {
      el.setAttribute("data-guide-focus", "");
      (el as HTMLElement).style.outline = "3px solid #F79009";
      (el as HTMLElement).style.outlineOffset = "4px";
    });
  }
  await page.waitForTimeout(400); // let animations (drawers, maps) settle
  await page.screenshot({
    path: path.resolve("apps", app, "public", "help", `${name}.jpg`),
    type: "jpeg",
    quality: 80,
  });
  if (focus) {
    await focus.first().evaluate((el) => {
      el.removeAttribute("data-guide-focus");
      (el as HTMLElement).style.outline = "";
      (el as HTMLElement).style.outlineOffset = "";
    });
  }
}

/** Prints a Help guide page to docs/guides/<file>.pdf (A4, with its screenshots). */
export async function printGuide(page: Page, url: string, file: string): Promise<void> {
  await page.goto(url);
  await page.locator("img.guide-shot").last().scrollIntoViewIfNeeded();
  await page.waitForFunction(() =>
    Array.from(document.querySelectorAll<HTMLImageElement>("img.guide-shot")).every(
      (image) => image.complete,
    ),
  );
  await page.emulateMedia({ media: "print" });
  await page.pdf({
    path: path.resolve("docs", "guides", `${file}.pdf`),
    format: "A4",
    printBackground: true,
    margin: { top: "16mm", bottom: "16mm", left: "14mm", right: "14mm" },
  });
  await page.emulateMedia({ media: "screen" });
}
