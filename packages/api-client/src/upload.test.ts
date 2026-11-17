import { describe, expect, it, vi } from "vitest";

import { createGeoApi } from "./client";
import { UploadError, uploadPhoto, type UploadProgress } from "./upload";

const BASE = "https://api.test";
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const image = {
  id: "00000000-0000-0000-0000-0000000000f1",
  key: "label-photo/2026/11/x.jpg",
  kind: "LABEL_PHOTO",
  size_bytes: 4,
  width: 1204,
  height: 1600,
  blur_score: 250,
  brightness: 130,
  checks: { blur_ok: true, brightness_ok: true, duplicate: null },
  warnings: [],
};
const photo = () => new Blob([new Uint8Array([0xff, 0xd8, 0xff, 0xd9])], { type: "image/jpeg" });

/** Scripted XMLHttpRequest: each send() resolves with the next outcome. */
function fakeXhr(outcomes: (number | "network")[]) {
  const sent: { method: string; url: string; headers: Record<string, string>; body: unknown }[] =
    [];
  class FakeXhr {
    upload: { onprogress: ((e: ProgressEvent) => void) | null } = { onprogress: null };
    status = 0;
    timeout = 0;
    onload: (() => void) | null = null;
    onerror: (() => void) | null = null;
    ontimeout: (() => void) | null = null;
    onabort: (() => void) | null = null;
    private method = "";
    private url = "";
    private headers: Record<string, string> = {};
    open(method: string, url: string) {
      this.method = method;
      this.url = url;
    }
    setRequestHeader(name: string, value: string) {
      this.headers[name] = value;
    }
    abort() {
      this.onabort?.();
    }
    send(body: unknown) {
      sent.push({ method: this.method, url: this.url, headers: this.headers, body });
      const outcome = outcomes.shift() ?? 200;
      queueMicrotask(() => {
        if (outcome === "network") {
          this.onerror?.();
          return;
        }
        this.upload.onprogress?.({ lengthComputable: true, loaded: 4, total: 4 } as ProgressEvent);
        this.status = outcome;
        this.onload?.();
      });
    }
  }
  return { sent, createXhr: () => new FakeXhr() as unknown as XMLHttpRequest };
}

function api(completeResponses: Response[] = [json(image)]) {
  let slots = 0;
  const calls: string[] = [];
  const fetch = vi.fn<typeof globalThis.fetch>(async (input) => {
    const url = input instanceof Request ? input.url : input.toString();
    calls.push(url);
    if (url.endsWith("/api/v1/uploads")) {
      slots++;
      return json(
        {
          key: image.key,
          upload_url: `/geo-images/${image.key}?X-Amz-Signature=sig${String(slots)}`,
          method: "PUT",
          headers: { "Content-Type": "image/jpeg" },
          expires_at: "2026-11-06T10:00:00Z",
          ticket: `ticket-${String(slots)}`,
        },
        201,
      );
    }
    if (url.endsWith("/api/v1/uploads/complete")) return completeResponses.shift() ?? json(image);
    return json({}, 404);
  });
  return { geo: createGeoApi({ baseUrl: BASE, fetch }), calls, slotCount: () => slots, fetch };
}

const noSleep = () => Promise.resolve();

describe("uploadPhoto", () => {
  it("gets a slot, PUTs the photo with progress, then completes it", async () => {
    const { geo, fetch } = api();
    const xhr = fakeXhr([200]);
    const progress: UploadProgress[] = [];
    const result = await uploadPhoto(geo, photo(), {
      kind: "LABEL_PHOTO",
      onProgress: (p) => progress.push(p),
      createXhr: xhr.createXhr,
      sleep: noSleep,
    });
    expect(result.id).toBe(image.id);
    expect(xhr.sent).toHaveLength(1);
    expect(xhr.sent[0]).toMatchObject({
      method: "PUT",
      url: `/geo-images/${image.key}?X-Amz-Signature=sig1`,
      headers: { "Content-Type": "image/jpeg" },
    });
    expect(progress.map((p) => p.phase)).toEqual(["uploading", "checking"]);

    const slotRequest = fetch.mock.calls[0]![0] as Request;
    expect(await slotRequest.clone().json()).toEqual({
      kind: "LABEL_PHOTO",
      content_type: "image/jpeg",
      size_bytes: 4,
    });
    const complete = fetch.mock.calls.at(-1)![0] as Request;
    expect(await complete.clone().json()).toEqual({ ticket: "ticket-1" });
  });

  it("retries the PUT on a flaky network with back-off", async () => {
    const { geo } = api();
    const xhr = fakeXhr(["network", 503, 200]);
    const sleep = vi.fn<(ms: number) => Promise<void>>(() => Promise.resolve());
    await uploadPhoto(geo, photo(), { kind: "VISIT_PHOTO", createXhr: xhr.createXhr, sleep });
    expect(xhr.sent).toHaveLength(3);
    expect(sleep.mock.calls.map(([ms]) => ms)).toEqual([1000, 3000]);
  });

  it("gets a fresh slot once when the signed URL has expired", async () => {
    const { geo, slotCount } = api();
    const xhr = fakeXhr([403, 200]);
    await uploadPhoto(geo, photo(), {
      kind: "VISIT_PHOTO",
      createXhr: xhr.createXhr,
      sleep: noSleep,
    });
    expect(slotCount()).toBe(2);
    expect(xhr.sent[1]!.url).toContain("sig2");
  });

  it("gives up with a clear error after repeated network failures", async () => {
    const { geo } = api();
    const xhr = fakeXhr(["network", "network", "network", "network"]);
    const err = await uploadPhoto(geo, photo(), {
      kind: "VISIT_PHOTO",
      createXhr: xhr.createXhr,
      sleep: noSleep,
    }).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(UploadError);
    expect((err as UploadError).code).toBe("network");
    expect((err as UploadError).message).toMatch(/saved on this phone/);
    expect(xhr.sent).toHaveLength(4);
  });

  it("does not retry a rejected upload", async () => {
    const { geo } = api();
    const xhr = fakeXhr([400]);
    const err = await uploadPhoto(geo, photo(), {
      kind: "VISIT_PHOTO",
      createXhr: xhr.createXhr,
      sleep: noSleep,
    }).catch((e: unknown) => e);
    expect((err as UploadError).code).toBe("storage_400");
    expect(xhr.sent).toHaveLength(1);
  });

  it("retries completion while photo checks are temporarily unavailable", async () => {
    const unavailable = json(
      { error: { code: "vision_unavailable", message: "Try again", request_id: "r" } },
      503,
    );
    const { geo, calls } = api([unavailable, json(image)]);
    const result = await uploadPhoto(geo, photo(), {
      kind: "VISIT_PHOTO",
      createXhr: fakeXhr([200]).createXhr,
      sleep: noSleep,
    });
    expect(result.id).toBe(image.id);
    expect(calls.filter((u) => u.endsWith("/complete"))).toHaveLength(2);
  });

  it("surfaces server validation errors from completion without retrying", async () => {
    const invalid = json(
      { error: { code: "invalid_image", message: "Not a usable photo", request_id: "r" } },
      422,
    );
    const { geo, calls } = api([invalid]);
    const err = await uploadPhoto(geo, photo(), {
      kind: "VISIT_PHOTO",
      createXhr: fakeXhr([200]).createXhr,
      sleep: noSleep,
    }).catch((e: unknown) => e);
    expect((err as Error).message).toBe("Not a usable photo");
    expect(calls.filter((u) => u.endsWith("/complete"))).toHaveLength(1);
  });

  it("refuses non-photo files and honours cancellation", async () => {
    const { geo } = api();
    const text = new Blob(["hello"], { type: "text/plain" });
    await expect(uploadPhoto(geo, text, { kind: "VISIT_PHOTO" })).rejects.toMatchObject({
      code: "unsupported_type",
    });

    const controller = new AbortController();
    controller.abort();
    await expect(
      uploadPhoto(geo, photo(), {
        kind: "VISIT_PHOTO",
        signal: controller.signal,
        createXhr: fakeXhr([200]).createXhr,
      }),
    ).rejects.toMatchObject({ code: "aborted" });
  });
});
