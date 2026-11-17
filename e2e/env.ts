export const ADMIN_URL = process.env.E2E_ADMIN_URL ?? "http://localhost:8080";
export const FIELD_URL = process.env.E2E_FIELD_URL ?? "http://localhost:8081";
export const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL ?? "admin@example.com";
export const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? "";
/** E2E_NATIVE=1: apps served by Vite without the nginx gateway (no gateway headers/limits). */
export const NATIVE = process.env.E2E_NATIVE === "1";
export const GATEWAY_ONLY = "checks the nginx gateway: run against the Docker stack (make up)";

export const runId = Date.now().toString(36);
export const engineerEmail = `e2e.engineer.${runId}@example.com`;
export const engineerPassword = "Field-work-2026";

if (!ADMIN_PASSWORD) throw new Error("Set E2E_ADMIN_PASSWORD for the end-to-end tests");
