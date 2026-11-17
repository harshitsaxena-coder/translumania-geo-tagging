import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { User } from "@geo/api-client";
import { describe, expect, it } from "vitest";

import { adminUser, fakeServer, json, renderApp, sessionHandler } from "../../test/harness";
import type { Settings } from "./queries";

const settings: Settings = {
  geofence: { default_radius_m: 100 },
  location: { weak_accuracy_m: 50 },
  photos: { min_blur_score: 60, min_brightness: 40, max_brightness: 235, max_photo_age_min: 30 },
  anomalies: { window_days: 7, max_manual_entries: 2, max_exceptions: 3 },
  verification: { overdue_after_days: 60 },
  console_models: { allowed_ref_numbers: ["825D", "825Dx"] },
  notifications: {
    email_enabled: true,
    sms_enabled: true,
    email_min_severity: "REVIEW",
    sms_min_severity: "EXCEPTION",
  },
  retention: { notifications_days: 90, sessions_days: 30 },
  extra_fields: { fields: [] },
  changes: [
    {
      section: "photos",
      updated_at: "2026-11-08T05:30:00Z",
      updated_by: { id: adminUser.id, full_name: "Asha Admin" },
    },
  ],
};

function setup(user: User = adminUser, refuse = false) {
  const session = sessionHandler(user);
  const puts: unknown[] = [];
  const server = fakeServer(async (req) => {
    const path = new URL(req.url).pathname;
    if (path === "/api/v1/settings" && req.method === "PUT") {
      const body = (await req.clone().json()) as Partial<Settings>;
      puts.push(body);
      if (refuse)
        return json(
          { error: { code: "validation_error", message: "Allowed distance: at most 5000" } },
          422,
        );
      return json({ ...settings, ...body });
    }
    if (path === "/api/v1/settings") return json(settings);
    if (path === "/api/v1/alerts/summary") return json({ open: 0, exceptions: 0 });
    return session(req);
  });
  return { ...server, puts };
}

describe("settings", () => {
  it("shows the rules in force and saves one card's sections", async () => {
    const { geo, puts } = setup();
    renderApp(geo, "/settings");
    const distance = await screen.findByLabelText("Allowed distance");
    expect(distance).toHaveValue("100");
    expect(screen.getByLabelText("Overdue after")).toHaveValue("60");
    expect(screen.getByLabelText("Keep sent alert emails and SMS for")).toHaveValue("90");
    expect(screen.getByText("825Dx")).toBeInTheDocument();
    expect(screen.getByText(/Last changed .* by Asha Admin/)).toBeInTheDocument();

    const location = distance.closest(".ant-card") as HTMLElement;
    const save = within(location).getByRole("button", { name: "Save location" });
    expect(save).toBeDisabled(); // nothing changed yet
    await userEvent.clear(distance);
    await userEvent.type(distance, "150");
    await userEvent.click(save);
    expect(await screen.findByText("Location saved. Applies to the next visit.")).toBeVisible();
    expect(puts).toEqual([
      { geofence: { default_radius_m: 150 }, location: { weak_accuracy_m: 50 } },
    ]);
    await waitFor(() => {
      expect(save).toBeDisabled();
    });
  });

  it("explains a refused change and can undo it", async () => {
    const { geo } = setup(adminUser, true);
    renderApp(geo, "/settings");
    const overdue = await screen.findByLabelText("Overdue after");
    const card = overdue.closest(".ant-card") as HTMLElement;
    await userEvent.clear(overdue);
    await userEvent.type(overdue, "90");
    await userEvent.click(within(card).getByRole("button", { name: "Save visits" }));
    expect(await within(card).findByText("Allowed distance: at most 5000")).toBeVisible();
    await userEvent.click(within(card).getByRole("button", { name: "Undo changes" }));
    await waitFor(() => {
      expect(within(card).getByLabelText("Overdue after")).toHaveValue("60");
    });
  });

  it("adds an extra question and saves only what its type uses", async () => {
    const { geo, puts } = setup();
    renderApp(geo, "/settings");
    await userEvent.click(await screen.findByRole("button", { name: /Add a question/ }));
    await userEvent.type(screen.getByLabelText("Question 1"), "Cath lab");
    await userEvent.click(screen.getByLabelText("Answer type 1"));
    await userEvent.click(await screen.findByTitle("Choice from a list"));
    const choices = screen.getByLabelText("Choices 1");
    await userEvent.type(choices, "Lab 1{enter}Lab 2{enter}");
    await userEvent.click(screen.getByRole("button", { name: "Save extra questions" }));
    expect(await screen.findByText(/Extra questions saved/)).toBeVisible();
    const sent = puts.at(-1) as { extra_fields: { fields: Record<string, unknown>[] } };
    expect(sent.extra_fields.fields).toEqual([
      expect.objectContaining({
        label: "Cath lab",
        type: "choice",
        where: "both",
        required: false,
        active: true,
        options: ["Lab 1", "Lab 2"],
        min: null,
        max: null,
      }),
    ]);
    expect(sent.extra_fields.fields[0]!.key).toMatch(/^q[a-z0-9]+$/);
  });

  it("is only for administrators", async () => {
    const viewer = { ...adminUser, role: "VIEWER" as const };
    const { geo, requests } = setup(viewer);
    renderApp(geo, "/settings");
    expect(await screen.findByText(/don.t have access|not allowed|permission/i)).toBeVisible();
    expect(screen.queryByRole("menuitem", { name: /Settings/ })).toBeNull();
    expect(requests.some((r) => new URL(r.url).pathname === "/api/v1/settings")).toBe(false);
  });
});
