import { screen, waitFor, within } from "@testing-library/react";
import type { User } from "@geo/api-client";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { adminUser, fakeServer, json, renderApp, sessionHandler } from "../../test/harness";
import { batchCsv, batchFileName, type Tag, type TagBatch } from "./queries";

const viewer = {
  ...adminUser,
  id: "00000000-0000-0000-0000-000000000005",
  role: "VIEWER" as const,
};
const hospital = { id: "00000000-0000-0000-0000-0000000000b1", name: "City Heart", city: "Pune" };

function tag(code: string, status: Tag["status"], extra: Partial<Tag> = {}): Tag {
  return {
    id: `00000000-0000-0000-0000-${code.replace("TG-", "").padStart(12, "0")}`,
    code,
    status,
    asset:
      status === "UNASSIGNED"
        ? null
        : {
            id: "00000000-0000-0000-0000-0000000000a1",
            serial_number: "SN825D00042",
            status: "VERIFIED",
            hospital,
          },
    assigned_at: status === "UNASSIGNED" ? null : "2026-11-01T10:00:00Z",
    revoked_at: status === "REVOKED" ? "2026-11-02T10:00:00Z" : null,
    revoke_reason: status === "REVOKED" ? "Damaged" : null,
    replaced_by_id: null,
    created_at: "2026-11-01T09:00:00Z",
    ...extra,
  };
}

const TAGS = [tag("TG-0001", "ACTIVE"), tag("TG-0002", "UNASSIGNED"), tag("TG-0003", "REVOKED")];
const BATCH: TagBatch = {
  count: 2,
  first_code: "TG-0010",
  last_code: "TG-0011",
  test_tags: true,
  tag_base_url: "https://staging.example.com",
  tags: [
    {
      id: "00000000-0000-0000-0000-000000000010",
      code: "TG-0010",
      url: "https://staging.example.com/t/aaaaaaaaaaaaaaaaaaaaaa",
    },
    {
      id: "00000000-0000-0000-0000-000000000011",
      code: "TG-0011",
      url: "https://staging.example.com/t/bbbbbbbbbbbbbbbbbbbbbb",
    },
  ],
};

function tagsServer(user: User = adminUser) {
  return fakeServer(async (req) => {
    const url = new URL(req.url);
    if (url.pathname === "/api/v1/tags" && req.method === "GET") {
      const status = url.searchParams.get("status");
      const items = TAGS.filter((t) => !status || t.status === status);
      return json({ items, total: items.length, limit: 25, offset: 0 });
    }
    if (url.pathname === "/api/v1/tags/batches") return json(BATCH, 201);
    if (url.pathname.endsWith("/revoke")) return json({ ...TAGS[0], status: "REVOKED" });
    if (url.pathname.endsWith("/replace")) return json({ ...TAGS[1], status: "ACTIVE" });
    return sessionHandler(user)(req);
  });
}

async function createBatch() {
  await userEvent.click(await screen.findByRole("button", { name: /Create tags$/ }));
  const dialog = await screen.findByRole("dialog");
  const count = within(dialog).getByRole("spinbutton");
  await userEvent.clear(count);
  await userEvent.type(count, "2");
  await userEvent.click(within(dialog).getByRole("button", { name: "Create tags" }));
  await screen.findByText("Save this file now. It is the only copy of the tag URLs.");
  return screen.getByRole("dialog");
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("NFC tags page", () => {
  it("lists tags with status and console", async () => {
    const { geo } = tagsServer();
    renderApp(geo, "/tags");
    expect(await screen.findByText("TG-0001")).toBeInTheDocument();
    expect(screen.getAllByText("SN825D00042")).toHaveLength(2); // active + revoked history
    expect(screen.getByText("Unassigned")).toBeInTheDocument();
    // (The revoke-reason column is hidden on narrow screens, as in jsdom.)
  });

  it("is read-only for client viewers", async () => {
    const { geo } = tagsServer(viewer);
    renderApp(geo, "/tags");
    expect(await screen.findByText("TG-0001")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Create tags/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Actions for/ })).toBeNull();
  });

  it("sends the status filter to the server", async () => {
    const { geo, requests } = tagsServer();
    renderApp(geo, "/tags");
    await screen.findByText("TG-0001");
    await userEvent.click(screen.getByRole("combobox", { name: "Filter by status" }));
    await userEvent.click(await screen.findByTitle("Revoked"));
    await waitFor(() => {
      expect(requests.some((r) => new URL(r.url).searchParams.get("status") === "REVOKED")).toBe(
        true,
      );
    });
  });
});

describe("creating tags", () => {
  it("keeps the CSV on screen and can't be closed until the file is saved", async () => {
    const { geo, requests } = tagsServer();
    renderApp(geo, "/tags");
    const dialog = await createBatch();

    const sent = requests.find((r) => r.url.endsWith("/tags/batches"));
    expect(await sent?.json()).toEqual({ count: 2 });
    expect(within(dialog).getByText("Test tags")).toBeInTheDocument();
    expect(within(dialog).getByRole("textbox", { name: "Tag CSV" })).toHaveValue(batchCsv(BATCH));

    const close = within(dialog).getByRole("button", { name: "Done" });
    expect(close).toBeDisabled();
    expect(within(dialog).queryByRole("button", { name: "Close" })).toBeNull(); // no X yet
    await userEvent.keyboard("{Escape}");
    expect(screen.getByRole("dialog")).toBeInTheDocument(); // Esc doesn't close it

    await userEvent.click(within(dialog).getByRole("checkbox", { name: "I have saved the file" }));
    expect(close).toBeEnabled();
    await userEvent.click(close);
    await waitFor(() => {
      expect(screen.queryByText(/only copy of the tag URLs/)).toBeNull();
    });
  });

  it("warns before leaving the page with an unsaved batch", async () => {
    const { geo } = tagsServer();
    const router = renderApp(geo, "/tags");
    await createBatch();

    const unload = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(unload);
    expect(unload.defaultPrevented).toBe(true);

    void router.navigate("/users");
    expect(await screen.findByText("Leave without saving the tag file?")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Stay" }));
    expect(router.state.location.pathname).toBe("/tags");
  });

  it("downloads the CSV and prints TG codes only", async () => {
    const { geo } = tagsServer();
    renderApp(geo, "/tags");
    const dialog = await createBatch();

    const click = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => undefined);
    URL.createObjectURL = vi.fn(() => "blob:tags");
    URL.revokeObjectURL = vi.fn();
    await userEvent.click(within(dialog).getByRole("button", { name: /Download CSV/ }));
    expect(click).toHaveBeenCalledOnce();
    expect((click.mock.contexts[0] as HTMLAnchorElement).download).toBe(
      "geo-tags-TG-0010-TG-0011-TEST.csv",
    );

    const print = vi.spyOn(window, "print").mockImplementation(() => undefined);
    await userEvent.click(within(dialog).getByRole("button", { name: /Print labels/ }));
    expect(print).toHaveBeenCalledOnce();
    expect(document.body.classList.contains("printing-labels")).toBe(true);
    const sheet = document.getElementById("label-sheet");
    expect(sheet?.textContent).toContain("TG-0010");
    expect(sheet?.textContent).toContain("TEST");
    expect(sheet?.innerHTML).not.toContain("/t/"); // no URLs (and no QR) on the printout
  });

  it("names files and builds CSV rows", () => {
    expect(batchCsv(BATCH).split("\n")[0]).toBe("code,url");
    expect(batchFileName({ ...BATCH, test_tags: false })).toBe("geo-tags-TG-0010-TG-0011.csv");
  });
});

describe("tag actions", () => {
  it("revokes a tag with a required reason", async () => {
    const { geo, requests } = tagsServer();
    renderApp(geo, "/tags");
    await userEvent.click(await screen.findByRole("button", { name: "Actions for TG-0001" }));
    await userEvent.click(await screen.findByText("Revoke"));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Revoke tag" }));
    expect(await within(dialog).findByText("Enter a reason")).toBeInTheDocument();

    await userEvent.type(within(dialog).getByLabelText("Reason"), "Tag damaged");
    await userEvent.click(within(dialog).getByRole("button", { name: "Revoke tag" }));
    await waitFor(() => {
      expect(requests.some((r) => r.url.endsWith(`/tags/${TAGS[0]!.id}/revoke`))).toBe(true);
    });
    const sent = requests.find((r) => r.url.endsWith("/revoke"));
    expect(await sent?.json()).toEqual({ reason: "Tag damaged" });
  });

  it("replaces an active tag with an unassigned one", async () => {
    const { geo, requests } = tagsServer();
    renderApp(geo, "/tags");
    await userEvent.click(await screen.findByRole("button", { name: "Actions for TG-0001" }));
    await userEvent.click(await screen.findByText("Replace tag"));
    const dialog = await screen.findByRole("dialog");

    await userEvent.click(within(dialog).getByRole("combobox", { name: "New tag" }));
    await userEvent.click(await screen.findByTitle("TG-0002"));
    await userEvent.type(within(dialog).getByLabelText("Reason"), "Peeled off");
    await userEvent.click(within(dialog).getByRole("button", { name: "Replace tag" }));

    await waitFor(() => {
      expect(requests.some((r) => r.url.endsWith("/replace"))).toBe(true);
    });
    const sent = requests.find((r) => r.url.endsWith("/replace"));
    expect(await sent?.json()).toEqual({ new_tag_id: TAGS[1]!.id, reason: "Peeled off" });
  });

  it("offers no actions on revoked tags and no replace on unassigned ones", async () => {
    const { geo } = tagsServer();
    renderApp(geo, "/tags");
    await screen.findByText("TG-0003");
    expect(screen.queryByRole("button", { name: "Actions for TG-0003" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Actions for TG-0002" }));
    expect(await screen.findByText("Revoke")).toBeInTheDocument();
    expect(screen.queryByText("Replace tag")).toBeNull();
  });
});
