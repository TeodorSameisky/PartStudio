import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// In development Vite serves the app and passes everything else on to Django.
const django = process.env.PARTSTUDIO_BACKEND ?? "http://127.0.0.1:8000";
const served_by_django = ["/api", "/accounts", "/static", "/oauth", "/mcp", "/.well-known"];

export default defineConfig(({ command }) => ({
  // In production Django serves the built files as static files.
  base: command === "build" ? "/static/app/" : "/",
  plugins: [react()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  build: {
    target: "baseline-widely-available",
    assetsInlineLimit: 0,
    rolldownOptions: {
      output: {
        // Libraries change less often than PartStudio, so browsers can keep them after an update.
        codeSplitting: {
          groups: [
            {
              name: "react",
              test: /node_modules[\\/](react|react-dom|scheduler)[\\/]/,
              priority: 1,
            },
            { name: "libraries", test: /node_modules/ },
          ],
        },
      },
    },
  },
  server: {
    host: "127.0.0.1",
    proxy: Object.fromEntries(served_by_django.map((path) => [path, { target: django }])),
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}"],
    setupFiles: ["src/test/setup.ts"],
    env: { TZ: "Europe/Berlin" },
    isolate: false, // one imitated browser for each worker instead of one for each file
    restoreMocks: true,
    unstubGlobals: true,
  },
}));
