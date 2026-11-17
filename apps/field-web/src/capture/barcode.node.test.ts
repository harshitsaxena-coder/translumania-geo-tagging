// @vitest-environment node
/**
 * The browser's barcode engine (zxing-wasm) on the four real console label photos. Runs the
 * same WebAssembly build and reader options as the app; the photos are the vision service's
 * fixtures. In the app each live frame is also tried at two scales (the tilted label 46893 needs
 * that); here the whole photo is decoded once, as a worst case.
 */
import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";
import path from "node:path";

import { prepareZXingModule, readBarcodes } from "zxing-wasm/reader";
import { describe, expect, it } from "vitest";

import { SERIAL_PATTERN } from "./barcode";

const require = createRequire(import.meta.url);
const WASM = require.resolve("zxing-wasm/reader/zxing_reader.wasm");
const FIXTURES = path.resolve(__dirname, "../../../../services/vision/tests/fixtures/labels");
const SERIALS = ["46893", "47074", "47878", "53941"];

// Node has no fetch for file paths: hand Emscripten the bytes of the same .wasm the app ships.
const wasmBinary = await readFile(WASM);
prepareZXingModule({
  overrides: {
    wasmBinary: wasmBinary.buffer.slice(
      wasmBinary.byteOffset,
      wasmBinary.byteOffset + wasmBinary.byteLength,
    ),
  },
});

describe("zxing-wasm on real labels", () => {
  it("reads the serial number from the label's DataMatrix", async () => {
    const decoded: string[] = [];
    for (const serial of SERIALS) {
      const image = await readFile(path.join(FIXTURES, `label-${serial}.jpg`));
      const results = await readBarcodes(new Uint8Array(image), {
        formats: ["DataMatrix"],
        tryHarder: true,
        tryRotate: true,
        maxNumberOfSymbols: 1,
      });
      const text = results.find((r) => r.isValid)?.text;
      if (text) {
        expect(text).toBe(serial); // never a wrong number
        decoded.push(text);
      }
    }
    // Whole-photo single pass: at least 3 of 4 (the server and live scanner retry at other
    // scales and read all 4).
    expect(decoded.length).toBeGreaterThanOrEqual(3);
  });

  it("only accepts serial-shaped text", () => {
    expect(SERIAL_PATTERN.test("53941")).toBe(true);
    expect(SERIAL_PATTERN.test("SN-825D-001")).toBe(true);
    expect(SERIAL_PATTERN.test("https://evil.example/x")).toBe(false);
    expect(SERIAL_PATTERN.test("ab")).toBe(false);
  });
});
