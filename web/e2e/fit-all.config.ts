import { defineConfig, devices } from "@playwright/test";

/**
 * The pages that must fit the screen (owner, 2026-12-26, issue #1041): each web/e2e/fit-*.spec.ts
 * opens page stories of Storybook, whose fake api holds long lists, at a laptop's sizes, and
 * checks the shell's content area does not scroll. Storybook's dev server is started here and
 * stopped at the end; no stack, no real api.
 *
 *   ops/agent-test.sh --name <caller> --playwright -c e2e/fit-all.config.ts
 */
const SPEC_PREFIX = "fit-";
const port = Number(process.env.E2E_STORYBOOK_PORT ?? 6116);
const url = `http://127.0.0.1:${String(port)}`;
process.env.E2E_STORYBOOK_URL = url;

export default defineConfig({
  testDir: ".",
  testMatch: new RegExp(`/${SPEC_PREFIX}[\\w-]+\\.spec\\.ts$`),
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  forbidOnly: true,
  timeout: 60_000,
  expect: { timeout: 15_000 },
  reporter: [["list"]],
  use: {
    ...devices["Desktop Chrome"],
    baseURL: url,
    trace: "retain-on-failure",
  },
  webServer: {
    command: `pnpm exec storybook dev -p ${String(port)} --host 127.0.0.1 --ci --no-open`,
    url,
    reuseExistingServer: false,
    timeout: 240_000,
  },
});
