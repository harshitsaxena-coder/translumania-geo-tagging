import { createReadStream, statSync } from "node:fs";
import path from "node:path";

import react from "@vitejs/plugin-react";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";

/**
 * Dev server only: serve the basemap (infra/tiles/*.pmtiles, built with `make tiles`) at /tiles/
 * with HTTP range requests, like the gateway does. Only plain *.pmtiles file names are served.
 */
function tiles(): Plugin {
  const dir = path.resolve(import.meta.dirname, "../../infra/tiles");
  return {
    name: "geo-tiles",
    configureServer(server) {
      server.middlewares.use("/tiles", (req, res, next) => {
        const name = decodeURIComponent((req.url ?? "").split("?")[0] ?? "").replace(/^\//, "");
        if (
          !/^[A-Za-z0-9_-]+\.pmtiles$/.test(name) ||
          !["GET", "HEAD"].includes(req.method ?? "")
        ) {
          next();
          return;
        }
        const file = path.join(dir, name);
        let size: number;
        try {
          size = statSync(file).size;
        } catch {
          res.statusCode = 404;
          res.end();
          return;
        }
        const match = /^bytes=(\d+)-(\d*)$/.exec(req.headers.range ?? "");
        const start = match ? Number(match[1]) : 0;
        const end = match?.[2] ? Math.min(Number(match[2]), size - 1) : size - 1;
        if (start > end || start >= size) {
          res.statusCode = 416;
          res.setHeader("Content-Range", `bytes */${size}`);
          res.end();
          return;
        }
        res.statusCode = match ? 206 : 200;
        res.setHeader("Content-Type", "application/vnd.pmtiles");
        res.setHeader("Accept-Ranges", "bytes");
        res.setHeader("Content-Length", String(end - start + 1));
        if (match) res.setHeader("Content-Range", `bytes ${start}-${end}/${size}`);
        if (req.method === "HEAD") {
          res.end();
          return;
        }
        createReadStream(file, { start, end }).pipe(res);
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), tiles()],
  server: {
    port: 5173,
    strictPort: true,
    // Same-origin in dev too, so the refresh cookie behaves exactly as behind the gateway.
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
    chunkSizeWarningLimit: 900,
    rollupOptions: {
      output: {
        // React rarely changes: keep it in its own long-cached chunk. Ant Design is left to
        // Rollup so each lazy page only pulls the components it actually uses.
        manualChunks(id: string) {
          if (/node_modules[\\/].pnpm[\\/](react|react-dom|react-router|scheduler)@/.test(id)) {
            return "react";
          }
          return undefined;
        },
      },
    },
  },
  test: {
    globals: true,
    environment: "jsdom",
    setupFiles: ["./src/test/setup.tsx"],
    css: false,
    testTimeout: 30_000,
    // One test file at a time: Ant Design + jsdom screens are heavy, and on an 8 GB machine that is
    // busy elsewhere parallel files time out at random. Sequential: ~2.5 min, reliable.
    fileParallelism: false,
  },
});
