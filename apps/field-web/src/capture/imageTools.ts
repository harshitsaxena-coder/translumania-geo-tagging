/**
 * On-device image helpers for the live camera.
 *
 * The blur score mirrors the vision service exactly (variance of the 4-neighbour Laplacian on a
 * grayscale copy scaled to 1000 px on the long side), so the phone's "blurry, retake?" hint uses
 * the same scale as the server's threshold (app_settings image_quality.min_blur_score, 60). The
 * server remains the authority; this only saves a wasted upload.
 */

export const PHOTO_MAX_SIDE = 1600; // enough detail for OCR, ~300-600 KB as JPEG
export const PHOTO_QUALITY = 0.85;
export const BLUR_SIDE = 1000;
export const BLUR_THRESHOLD = 60;

export interface CapturedPhoto {
  blob: Blob;
  width: number;
  height: number;
  /** Device time the shutter was pressed (ISO 8601): the photo's freshness evidence. */
  capturedAt: string;
  blurScore: number;
}

export function fitWithin(width: number, height: number, maxSide: number) {
  const scale = Math.min(1, maxSide / Math.max(width, height));
  return {
    width: Math.max(1, Math.round(width * scale)),
    height: Math.max(1, Math.round(height * scale)),
  };
}

/** ITU-R BT.601 luma, the same weights Pillow's convert("L") uses. */
export function toGray(data: Uint8ClampedArray, width: number, height: number): Float32Array {
  const gray = new Float32Array(width * height);
  for (let i = 0, p = 0; i < gray.length; i++, p += 4) {
    gray[i] = ((data[p] ?? 0) * 299 + (data[p + 1] ?? 0) * 587 + (data[p + 2] ?? 0) * 114) / 1000;
  }
  return gray;
}

/** Variance of the Laplacian (kernel 0 1 0 / 1 -4 1 / 0 1 0), borders excluded. */
export function laplacianVariance(gray: Float32Array, width: number, height: number): number {
  if (width < 3 || height < 3) return 0;
  let sum = 0;
  let sumSq = 0;
  let n = 0;
  for (let y = 1; y < height - 1; y++) {
    const row = y * width;
    for (let x = 1; x < width - 1; x++) {
      const i = row + x;
      const at = (k: number) => gray[k] ?? 0;
      const v = at(i - width) + at(i + width) + at(i - 1) + at(i + 1) - 4 * at(i);
      sum += v;
      sumSq += v * v;
      n++;
    }
  }
  const mean = sum / n;
  return sumSq / n - mean * mean;
}

function canvas(width: number, height: number) {
  const c = document.createElement("canvas");
  c.width = width;
  c.height = height;
  const ctx = c.getContext("2d", { willReadFrequently: true });
  if (!ctx) throw new Error("Canvas is not available");
  return { c, ctx };
}

/** Blur score of any drawable source, on the server's 1000 px scale. */
export function blurScoreOf(source: CanvasImageSource, width: number, height: number): number {
  const size = fitWithin(width, height, BLUR_SIDE);
  const { ctx } = canvas(size.width, size.height);
  ctx.drawImage(source, 0, 0, size.width, size.height);
  const { data } = ctx.getImageData(0, 0, size.width, size.height);
  return laplacianVariance(toGray(data, size.width, size.height), size.width, size.height);
}

/** Grab the current video frame as a downscaled JPEG (no EXIF: freshness = capturedAt). */
export async function captureFrame(video: HTMLVideoElement): Promise<CapturedPhoto> {
  const capturedAt = new Date().toISOString();
  const size = fitWithin(video.videoWidth, video.videoHeight, PHOTO_MAX_SIDE);
  const { c, ctx } = canvas(size.width, size.height);
  ctx.drawImage(video, 0, 0, size.width, size.height);
  const blurScore = blurScoreOf(c, size.width, size.height);
  const blob = await new Promise<Blob>((resolve, reject) => {
    c.toBlob(
      (b) => {
        if (b) resolve(b);
        else reject(new Error("Could not encode the photo"));
      },
      "image/jpeg",
      PHOTO_QUALITY,
    );
  });
  return { blob, width: size.width, height: size.height, capturedAt, blurScore };
}

/** Pixels of the current video frame, scaled down for barcode decoding. */
export function frameImageData(video: HTMLVideoElement, maxSide: number): ImageData {
  const size = fitWithin(video.videoWidth, video.videoHeight, maxSide);
  const { ctx } = canvas(size.width, size.height);
  ctx.drawImage(video, 0, 0, size.width, size.height);
  return ctx.getImageData(0, 0, size.width, size.height);
}
