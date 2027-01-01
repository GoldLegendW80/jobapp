import { defineConfig, devices } from "@playwright/test";

/**
 * The installed app (UI27, #1065): the service worker, the manifest and the update of a page left
 * open, on the production build. No stack: the config builds the app, and each test serves it with
 * a small server of its own (pwa-server.ts), whose api the test answers and which it can stop.
 *
 *   ops/agent-test.sh --name <task> --playwright -c e2e/pwa-all.config.ts
 *
 * .github/scripts/e2e_groups.py reads SPEC_PREFIX below to know which files that covers.
 */
const SPEC_PREFIX = "pwa";

export default defineConfig({
  testDir: ".",
  testMatch: new RegExp(`/${SPEC_PREFIX}[\\w-]*\\.spec\\.ts$`),
  globalSetup: "./pwa-build.ts",
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  forbidOnly: true,
  timeout: 60_000,
  expect: { timeout: 15_000 },
  reporter: [["list"]],
  use: {
    trace: "retain-on-failure",
    // The one group that runs the service worker.
    serviceWorkers: "allow",
    ...devices["Desktop Chrome"],
  },
});
