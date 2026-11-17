import type { Tone } from "./tokens";

export type Role = "ADMIN" | "VIEWER" | "SALES" | "ENGINEER";

export const roleLabel: Record<Role, string> = {
  ADMIN: "Administrator",
  VIEWER: "Client viewer",
  SALES: "Sales",
  ENGINEER: "Service engineer",
};

/** Which app each role uses: field staff never get the admin dashboard and vice versa. */
export const roleApp: Record<Role, "admin" | "field"> = {
  ADMIN: "admin",
  VIEWER: "admin",
  SALES: "field",
  ENGINEER: "field",
};

export type AssetStatus =
  "PENDING_VERIFICATION" | "VERIFIED" | "NEEDS_REVIEW" | "EXCEPTION" | "RETIRED";

export const assetStatusMeta: Record<AssetStatus, { label: string; tone: Tone }> = {
  PENDING_VERIFICATION: { label: "Pending", tone: "info" },
  VERIFIED: { label: "Verified", tone: "success" },
  NEEDS_REVIEW: { label: "Needs review", tone: "warning" },
  EXCEPTION: { label: "Exception", tone: "danger" },
  RETIRED: { label: "Retired", tone: "neutral" },
};
