/**
 * Photo upload for the field app (task E7-4): slot → PUT to storage → complete.
 *
 * Built for weak hospital networks:
 * - the PUT goes straight to object storage (same-origin path proxied by the gateway), with
 *   progress events (XMLHttpRequest: fetch can't report upload progress);
 * - network failures and 5xx are retried with back-off; an expired pre-signed URL (403) gets one
 *   fresh slot;
 * - "complete" is retried while the vision service is briefly unavailable (503) and is
 *   idempotent on the server, so a dropped response is safe to retry.
 */
import { unwrap, type GeoApi } from "./client";
import { ApiError } from "./errors";
import type { components } from "./schema";

export type ImageKind = components["schemas"]["ImageKind"];
export type UploadedImage = components["schemas"]["ImageOut"];
type UploadSlot = components["schemas"]["UploadSlot"];
type ImageType = components["schemas"]["UploadRequest"]["content_type"];

export interface UploadProgress {
  loaded: number;
  total: number;
  phase: "uploading" | "checking";
}

export interface UploadOptions {
  kind: ImageKind;
  onProgress?: (progress: UploadProgress) => void;
  signal?: AbortSignal;
  /** Attempts per step (PUT, complete). Default 4. */
  maxAttempts?: number;
  /** Test seams. */
  createXhr?: () => XMLHttpRequest;
  sleep?: (ms: number) => Promise<void>;
}

export class UploadError extends Error {
  readonly code: string;
  constructor(code: string, message: string) {
    super(message);
    this.name = "UploadError";
    this.code = code;
  }
}

const IMAGE_TYPES: readonly ImageType[] = ["image/jpeg", "image/png", "image/webp"];
const BACKOFF_MS = [1_000, 3_000, 8_000];
const backoff = (attempt: number) => BACKOFF_MS[attempt - 1] ?? 8_000;

const defaultSleep = (ms: number) =>
  new Promise<void>((resolve) => {
    setTimeout(resolve, ms);
  });

class PutFailure extends Error {
  constructor(
    readonly status: number, // 0 = network error / timeout
    readonly retryable: boolean,
  ) {
    super(`upload failed (${String(status)})`);
  }
}

function put(
  slot: UploadSlot,
  blob: Blob,
  createXhr: () => XMLHttpRequest,
  onProgress: ((p: UploadProgress) => void) | undefined,
  signal: AbortSignal | undefined,
): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = createXhr();
    xhr.open(slot.method, slot.upload_url);
    for (const [name, value] of Object.entries(slot.headers)) xhr.setRequestHeader(name, value);
    xhr.timeout = 120_000;
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable)
        onProgress?.({ loaded: e.loaded, total: e.total, phase: "uploading" });
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) resolve();
      else reject(new PutFailure(xhr.status, xhr.status >= 500));
    };
    xhr.onerror = () => {
      reject(new PutFailure(0, true));
    };
    xhr.ontimeout = () => {
      reject(new PutFailure(0, true));
    };
    xhr.onabort = () => {
      reject(new UploadError("aborted", "Upload cancelled"));
    };
    signal?.addEventListener("abort", () => {
      xhr.abort();
    });
    xhr.send(blob);
  });
}

export async function uploadPhoto(
  geo: GeoApi,
  blob: Blob,
  {
    kind,
    onProgress,
    signal,
    maxAttempts = 4,
    createXhr = () => new XMLHttpRequest(),
    sleep = defaultSleep,
  }: UploadOptions,
): Promise<UploadedImage> {
  const contentType = blob.type as ImageType;
  if (!IMAGE_TYPES.includes(contentType)) {
    throw new UploadError("unsupported_type", "Only camera photos (JPEG/PNG/WebP) can be uploaded");
  }
  const newSlot = async () =>
    unwrap(
      await geo.api.POST("/api/v1/uploads", {
        body: { kind, content_type: contentType, size_bytes: blob.size },
      }),
    );
  const checkAborted = () => {
    if (signal?.aborted) throw new UploadError("aborted", "Upload cancelled");
  };

  // 1-2. Slot + PUT with retries.
  let slot = await newSlot();
  let refreshed = false;
  for (let attempt = 1; ; attempt++) {
    checkAborted();
    try {
      await put(slot, blob, createXhr, onProgress, signal);
      break;
    } catch (err) {
      if (!(err instanceof PutFailure)) throw err;
      if (err.status === 403 && !refreshed) {
        slot = await newSlot(); // URL expired while retrying on a slow network
        refreshed = true;
        attempt--;
        continue;
      }
      if (!err.retryable || attempt >= maxAttempts) {
        throw new UploadError(
          err.status === 0 ? "network" : `storage_${String(err.status)}`,
          err.status === 0
            ? "No connection. The photo is saved on this phone; try again when you have signal."
            : "The photo couldn't be uploaded. Take it again.",
        );
      }
      await sleep(backoff(attempt));
    }
  }

  // 3. Complete (server checks quality and duplicates).
  onProgress?.({ loaded: blob.size, total: blob.size, phase: "checking" });
  for (let attempt = 1; ; attempt++) {
    checkAborted();
    try {
      return unwrap(
        await geo.api.POST("/api/v1/uploads/complete", { body: { ticket: slot.ticket } }),
      );
    } catch (err) {
      const retryable =
        (err instanceof ApiError && (err.status === 503 || err.status >= 500)) ||
        err instanceof TypeError; // fetch network failure
      if (!retryable || attempt >= maxAttempts) throw err;
      await sleep(backoff(attempt));
    }
  }
}
