import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5174,
    strictPort: true,
    // GEO_API_PROXY overrides the local API address (e.g. when port 8000 is taken).
    proxy: {
      "/api": { target: process.env.GEO_API_PROXY ?? "http://127.0.0.1:8000", changeOrigin: false },
      // Pre-signed image URLs are same-origin paths (/<bucket>/<key>?X-Amz-...). Forward them to
      // the storage endpoint with its own Host header, which is what the URL was signed for.
      [`/${process.env.GEO_S3_BUCKET ?? "geo-images"}/`]: {
        target: process.env.GEO_S3_PROXY ?? "http://127.0.0.1:8333",
        changeOrigin: true,
      },
    },
  },
  build: {
    target: "es2022",
    sourcemap: false,
    // Fonts are always separate files: the CSP allows fonts from our origin only (no data: URIs).
    assetsInlineLimit: (file: string) => (/\.(woff2?|ttf|otf)$/.test(file) ? false : undefined),
  },
  test: {
    globals: true,
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    css: false,
    testTimeout: 30_000,
  },
});
