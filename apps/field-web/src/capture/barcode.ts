/**
 * DataMatrix decoding in the browser with zxing-wasm (zxing-cpp compiled to WebAssembly, the
 * same engine the vision service uses). The .wasm file is bundled with the app and served from
 * our own origin: the default CDN download would be blocked by the CSP (connect-src 'self') and
 * would leak usage to a third party. Loaded lazily, only on screens that scan.
 *
 * The console labels' DataMatrix holds the serial number as plain text (e.g. "53941"), verified
 * on the four real label photos. Each frame is tried at two scales: a tilted label that fails at
 * one size usually decodes at another (the same multi-scale retry the server uses).
 */
import wasmUrl from "zxing-wasm/reader/zxing_reader.wasm?url";

type Reader = typeof import("zxing-wasm/reader");

let reader: Promise<Reader> | null = null;

function loadReader(): Promise<Reader> {
  reader ??= import("zxing-wasm/reader").then((mod) => {
    mod.prepareZXingModule({
      overrides: {
        locateFile: (path: string, prefix: string) =>
          path.endsWith(".wasm") ? wasmUrl : prefix + path,
      },
    });
    return mod;
  });
  return reader;
}

/** Serial numbers are short alphanumerics; anything else in a DataMatrix is ignored. */
export const SERIAL_PATTERN = /^[A-Za-z0-9-]{3,32}$/;

export async function decodeSerial(frames: ImageData[]): Promise<string | null> {
  const { readBarcodes } = await loadReader();
  for (const frame of frames) {
    const results = await readBarcodes(frame, {
      formats: ["DataMatrix"],
      tryHarder: true,
      tryRotate: true,
      maxNumberOfSymbols: 1,
    });
    const text = results.find((r) => r.isValid)?.text.trim();
    if (text && SERIAL_PATTERN.test(text)) return text;
  }
  return null;
}

/** Start fetching/compiling the decoder early (e.g. when the camera opens). */
export function preloadDecoder(): void {
  void loadReader();
}
