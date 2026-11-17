import "fake-indexeddb/auto";

import { act, render, renderHook, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CameraCapture } from "./CameraCapture";
import { deleteDraft, loadDraft, photoBlob, photoData, purgeOldDrafts, saveDraft } from "./drafts";
import { GpsStatus } from "./GpsStatus";
import { fitWithin, laplacianVariance, toGray } from "./imageTools";
import { useGeolocation } from "./useGeolocation";

// ---------------------------------------------------------------- blur maths

describe("on-device blur score", () => {
  it("is zero for a flat image and high for sharp edges", () => {
    const flat = new Float32Array(100).fill(128);
    expect(laplacianVariance(flat, 10, 10)).toBe(0);

    const checker = new Float32Array(100).map((_, i) =>
      ((i % 10) + Math.floor(i / 10)) % 2 ? 255 : 0,
    );
    expect(laplacianVariance(checker, 10, 10)).toBeGreaterThan(100_000);
    expect(laplacianVariance(new Float32Array(4), 2, 2)).toBe(0); // too small to measure
  });

  it("matches the Laplacian definition on a known image", () => {
    // 3x3 with a single bright centre: interior Laplacian = 4 neighbours (0) - 4 * 9 = -36
    const img = new Float32Array([0, 0, 0, 0, 9, 0, 0, 0, 0]);
    expect(laplacianVariance(img, 3, 3)).toBe(0); // one interior pixel: variance 0
    const img4 = new Float32Array(16);
    img4[5] = 9; // 4x4, interior pixels 5,6,9,10
    // values: p5=-36, p6=9, p9=9, p10=0 → mean -4.5, variance = (992.25+182.25*2+20.25)/4
    expect(laplacianVariance(img4, 4, 4)).toBeCloseTo(344.25, 5);
  });

  it("uses the same grey weights as the server and keeps aspect ratio when scaling", () => {
    const rgba = new Uint8ClampedArray([255, 0, 0, 255, 0, 255, 0, 255, 0, 0, 255, 255]);
    expect(Array.from(toGray(rgba, 3, 1)).map((v) => Math.round(v * 10) / 10)).toEqual([
      76.2, 149.7, 29.1,
    ]);
    expect(fitWithin(1920, 1080, 1600)).toEqual({ width: 1600, height: 900 });
    expect(fitWithin(800, 600, 1600)).toEqual({ width: 800, height: 600 }); // never upscales
  });
});

// ---------------------------------------------------------------- GPS

type Success = (p: GeolocationPosition) => void;
type Failure = (e: GeolocationPositionError) => void;

function mockGeolocation() {
  const watchers: { success: Success; failure: Failure }[] = [];
  const clearWatch = vi.fn();
  const geo = {
    watchPosition: vi.fn((success: Success, failure: Failure) => {
      watchers.push({ success, failure });
      return watchers.length;
    }),
    clearWatch,
    getCurrentPosition: vi.fn(),
  };
  Object.defineProperty(navigator, "geolocation", { value: geo, configurable: true });
  const position = (accuracy: number, lat = 18.52) =>
    ({
      coords: { latitude: lat, longitude: 73.85, accuracy },
      timestamp: Date.UTC(2026, 10, 6),
    }) as GeolocationPosition;
  const error = (code: number) =>
    ({
      code,
      PERMISSION_DENIED: 1,
      POSITION_UNAVAILABLE: 2,
      TIMEOUT: 3,
    }) as GeolocationPositionError;
  return { watchers, clearWatch, position, error };
}

describe("useGeolocation", () => {
  beforeEach(() => {
    Object.defineProperty(window, "isSecureContext", { value: true, configurable: true });
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("keeps the best reading and stops once it is accurate enough", () => {
    const geo = mockGeolocation();
    const { result } = renderHook(() => useGeolocation({ targetAccuracyM: 25 }));
    expect(result.current.status).toBe("locating");
    act(() => {
      geo.watchers[0]!.success(geo.position(120));
    });
    expect(result.current).toMatchObject({ status: "locating", fix: { accuracy: 120 } });
    act(() => {
      geo.watchers[0]!.success(geo.position(300)); // worse reading is ignored
    });
    expect(result.current.fix?.accuracy).toBe(120);
    act(() => {
      geo.watchers[0]!.success(geo.position(12, 18.53));
    });
    expect(result.current).toMatchObject({
      status: "ready",
      fix: { lat: 18.53, lng: 73.85, accuracy: 12, capturedAt: "2026-11-06T00:00:00.000Z" },
    });
    expect(geo.clearWatch).toHaveBeenCalled(); // battery: stop watching
  });

  it("settles for the best reading when time runs out", () => {
    vi.useFakeTimers();
    const geo = mockGeolocation();
    const { result } = renderHook(() => useGeolocation({ maxWaitMs: 5000 }));
    act(() => {
      geo.watchers[0]!.success(geo.position(80));
    });
    act(() => {
      vi.advanceTimersByTime(5000);
    });
    expect(result.current.status).toBe("weak");
  });

  it("reports blocked and missing location, and retries", () => {
    vi.useFakeTimers();
    const geo = mockGeolocation();
    const { result } = renderHook(() => useGeolocation({ maxWaitMs: 5000 }));
    act(() => {
      geo.watchers[0]!.failure(geo.error(1));
    });
    expect(result.current.status).toBe("denied");

    act(() => {
      result.current.retry();
    });
    expect(result.current.status).toBe("locating");
    expect(geo.watchers).toHaveLength(2);
    act(() => {
      vi.advanceTimersByTime(5000);
    });
    expect(result.current.status).toBe("unavailable");
  });

  it("explains that location needs HTTPS or a capable browser", () => {
    mockGeolocation();
    Object.defineProperty(window, "isSecureContext", { value: false, configurable: true });
    const { result } = renderHook(() => useGeolocation());
    expect(result.current.status).toBe("insecure");
    render(<GpsStatus geo={result.current} />);
    expect(screen.getByRole("alert")).toHaveTextContent("https://");
  });

  it("shows accuracy and a retry button for weak fixes", async () => {
    const retry = vi.fn();
    render(
      <GpsStatus
        geo={{
          status: "weak",
          fix: { lat: 1, lng: 2, accuracy: 74.6, capturedAt: "2026-11-06T00:00:00Z" },
          retry,
        }}
      />,
    );
    expect(screen.getByText(/accurate to about 75 m/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(retry).toHaveBeenCalledOnce();
  });
});

// ---------------------------------------------------------------- camera (states jsdom can show)

describe("CameraCapture", () => {
  beforeEach(() => {
    Object.defineProperty(window, "isSecureContext", { value: true, configurable: true });
  });

  it("explains a blocked camera and can retry", async () => {
    const getUserMedia = vi
      .fn()
      .mockRejectedValue(new DOMException("Permission denied", "NotAllowedError"));
    Object.defineProperty(navigator, "mediaDevices", {
      value: { getUserMedia },
      configurable: true,
    });
    render(<CameraCapture onCapture={vi.fn()} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Camera access is blocked");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(getUserMedia).toHaveBeenCalledTimes(2);
    expect(getUserMedia.mock.calls[0]![0]).toMatchObject({
      audio: false,
      video: { facingMode: { ideal: "environment" } }, // rear camera
    });
  });

  it("reports a missing camera and an insecure page", () => {
    Object.defineProperty(navigator, "mediaDevices", { value: undefined, configurable: true });
    const { unmount } = render(<CameraCapture onCapture={vi.fn()} />);
    expect(screen.getByRole("alert")).toHaveTextContent("No camera is available");
    unmount();
    Object.defineProperty(window, "isSecureContext", { value: false, configurable: true });
    render(<CameraCapture onCapture={vi.fn()} />);
    expect(screen.getByRole("alert")).toHaveTextContent("secure connection");
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("never offers a gallery or file picker", () => {
    Object.defineProperty(navigator, "mediaDevices", {
      value: { getUserMedia: vi.fn(() => new Promise(() => undefined)) },
      configurable: true,
    });
    const { container } = render(<CameraCapture onCapture={vi.fn()} />);
    expect(container.querySelector('input[type="file"]')).toBeNull();
    expect(screen.getByText("Starting camera…")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Take photo" })).toBeDisabled();
  });
});

// ---------------------------------------------------------------- drafts

describe("drafts on the phone", () => {
  it("saves, loads and deletes a draft with photos", async () => {
    const blob = new Blob(["jpeg-bytes"], { type: "image/jpeg" });
    const stored = await photoData(blob);
    await saveDraft({
      id: "register:TG-0042",
      fields: { floor: "2", room: "Cath Lab 1" },
      photos: [
        {
          id: "p1",
          kind: "LABEL_PHOTO",
          ...stored,
          capturedAt: "2026-11-06T09:00:00Z",
          width: 1204,
          height: 1600,
          blurScore: 250,
        },
      ],
    });
    const draft = await loadDraft("register:TG-0042");
    expect(draft?.fields).toEqual({ floor: "2", room: "Cath Lab 1" });
    const restored = photoBlob(draft!.photos[0]!);
    expect(restored.type).toBe("image/jpeg");
    const bytes = new Uint8Array((await photoData(restored)).data);
    expect(new TextDecoder().decode(bytes)).toBe("jpeg-bytes");
    expect(draft?.updatedAt).toBeTruthy();

    await deleteDraft("register:TG-0042");
    expect(await loadDraft("register:TG-0042")).toBeNull();
  });

  it("purges drafts left unfinished for a week", async () => {
    await purgeOldDrafts(new Date(Date.now() + 365 * 24 * 3600 * 1000)); // start empty
    await saveDraft({ id: "old", fields: {}, photos: [] });
    await saveDraft({ id: "new", fields: {}, photos: [] });
    const eightDaysLater = new Date(Date.now() + 8 * 24 * 3600 * 1000);
    expect(await purgeOldDrafts(eightDaysLater)).toBe(2);
    await saveDraft({ id: "fresh", fields: {}, photos: [] });
    expect(await purgeOldDrafts()).toBe(0);
    expect(await loadDraft("fresh")).not.toBeNull();
  });
});
