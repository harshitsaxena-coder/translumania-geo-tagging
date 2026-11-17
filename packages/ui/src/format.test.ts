import { describe, expect, it } from "vitest";

import { isChunkLoadError } from "./errors";
import { formatDateTime, formatRelative, initials } from "./format";
import { roleApp, roleLabel } from "./labels";

describe("formatRelative", () => {
  const now = new Date("2026-11-05T12:00:00Z");
  it.each([
    ["2026-11-05T11:59:40Z", "just now"],
    ["2026-11-05T11:55:00Z", "5 minutes ago"],
    ["2026-11-05T09:00:00Z", "3 hours ago"],
    ["2026-11-04T12:00:00Z", "yesterday"],
  ])("%s -> %s", (iso, expected) => {
    expect(formatRelative(iso, now)).toBe(expected);
  });

  it("handles missing and invalid values", () => {
    expect(formatRelative(null)).toBe("Never");
    expect(formatRelative("not-a-date")).toBe("—");
  });
});

describe("formatDateTime", () => {
  it("formats valid dates and dashes invalid ones", () => {
    expect(formatDateTime("2026-11-05T12:00:00Z")).toMatch(/2026/);
    expect(formatDateTime(undefined)).toBe("—");
  });
});

describe("initials", () => {
  it.each([
    ["Priya Nair", "PN"],
    ["  ravi  kumar mehta ", "RM"],
    ["Admin", "A"],
    ["", "?"],
  ])("%s -> %s", (name, expected) => {
    expect(initials(name)).toBe(expected);
  });
});

describe("roles", () => {
  it("routes every role to exactly one app and has a label", () => {
    for (const role of ["ADMIN", "VIEWER", "SALES", "ENGINEER"] as const) {
      expect(roleLabel[role]).toBeTruthy();
      expect(["admin", "field"]).toContain(roleApp[role]);
    }
  });
});

describe("isChunkLoadError", () => {
  it("recognises failed page downloads across browsers", () => {
    expect(
      isChunkLoadError(new TypeError("Failed to fetch dynamically imported module: /a.js")),
    ).toBe(true);
    expect(isChunkLoadError(new TypeError("Importing a module script failed."))).toBe(true);
    expect(isChunkLoadError(new Error("error loading dynamically imported module"))).toBe(true);
    expect(isChunkLoadError(new Error("Cannot read properties of undefined"))).toBe(false);
    expect(isChunkLoadError("not an error")).toBe(false);
  });
});
