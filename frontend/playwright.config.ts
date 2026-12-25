import { defineConfig, devices } from "@playwright/test";

/**
 * The built app in a real browser, against the real backend with the example library.
 * backend/tests/e2e.py starts it and needs the PostgreSQL of the other tests.
 *
 * E2E_CHANNEL=msedge uses the Edge that is installed instead of a browser of Playwright.
 */
const address = "http://localhost:8765";
const ci = Boolean(process.env.CI);
const channel = process.env.E2E_CHANNEL;

export default defineConfig({
  testDir: "e2e",
  fullyParallel: true,
  forbidOnly: ci,
  retries: ci ? 1 : 0,
  workers: 4,
  reporter: ci ? [["github"], ["html", { open: "never" }]] : "list",
  timeout: 60_000,
  expect: { timeout: 7_000 },
  use: {
    ...devices["Desktop Chrome"],
    viewport: { width: 1440, height: 900 },
    baseURL: address,
    locale: "en-GB",
    timezoneId: "Europe/Berlin",
    trace: "retain-on-failure",
    ...(channel && { channel }),
    // The server listens only there. Without this the browser first waits for an answer on ::1.
    launchOptions: { args: ["--host-resolver-rules=MAP localhost 127.0.0.1"] },
  },
  projects: [
    { name: "sign-in", testMatch: "people.setup.ts" },
    { name: "app", dependencies: ["sign-in"] },
  ],
  webServer: {
    command: "npm run build && uv run --directory ../backend python -m tests.e2e",
    url: `${address}/readyz`,
    timeout: 120_000,
    reuseExistingServer: !ci,
  },
});
