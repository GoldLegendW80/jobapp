import { defineConfig, devices } from "@playwright/test";

/**
 * The pages fit the screen (owner, 2026-12-26, #1039 to #1043): each web/e2e/fit-*.spec.ts opens
 * page stories of Storybook, which render the real routes, shell and pages with the fake api of
 * src/test and the fixtures of src/design-system, and checks that the shell's content area does
 * not scroll at 1280 by 720 and 1512 by 778. No stack: Playwright starts Storybook and stops it.
 *
 *   fit-settings  Settings (Search, Applying, Account), Templates, Admin (Users, Agents, an agent)
 *
 *   ops/agent-test.sh --name <task> --playwright -c e2e/fit-all.config.ts
 */
const SPEC_PREFIX = "fit-";

const port = Number(process.env.E2E_STORYBOOK_PORT ?? 6106);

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
    baseURL: `http://127.0.0.1:${port}`,
    trace: "retain-on-failure",
    ...devices["Desktop Chrome"],
    channel: process.env.E2E_CHANNEL,
  },
  webServer: {
    command: `pnpm exec storybook dev --ci --no-open --host 127.0.0.1 -p ${port}`,
    url: `http://127.0.0.1:${port}/iframe.html`,
    reuseExistingServer: false,
    timeout: 180_000,
  },
});
