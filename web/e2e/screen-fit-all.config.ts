import { defineConfig, devices } from "@playwright/test";

/**
 * Every page fits the screen (owner, 2026-12-26, #1039): each web/e2e/screen-fit-*.spec.ts opens
 * Pages stories of Storybook, the real routes, shell and pages on the fake api of src/test, and
 * checks at a laptop's sizes that the white panel does not scroll. No stack: the config builds
 * Storybook and serves it on a port of its own.
 *
 *   ops/agent-test.sh --name <task> --playwright -c e2e/screen-fit-all.config.ts
 *
 * A page task adds its spec as screen-fit-<pages>.spec.ts and it runs here;
 * .github/scripts/e2e_groups.py reads SPEC_PREFIX below to know which files that covers.
 */
const SPEC_PREFIX = "screen-fit-";
const port = Number(process.env.E2E_STORYBOOK_PORT ?? 6107);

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
  },
  webServer: {
    // E2E_STORYBOOK_BUILT=1 serves the storybook-static folder already built.
    command: `${process.env.E2E_STORYBOOK_BUILT ? "" : "pnpm exec storybook build -o storybook-static --quiet < /dev/null && "}python3 -m http.server ${port} --bind 127.0.0.1 --directory storybook-static`,
    // The server starts in this folder, e2e/; the build and the folder it serves are web/'s.
    cwd: "..",
    url: `http://127.0.0.1:${port}/iframe.html`,
    reuseExistingServer: false,
    timeout: 300_000,
  },
});
