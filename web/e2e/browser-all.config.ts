import { defineConfig, devices } from "@playwright/test";

/**
 * Every journey of the browser module in one Playwright run, against a running stack through
 * Caddy with its browser (compose profile `browser`) and the static pages of
 * tests/browser_pages/ (tests/browser-pages.compose.yml, service pages): each
 * web/e2e/browser-*.spec.ts, one after the other, on the one browser of the stack, each with
 * accounts of its own. No journey ever opens a real site, and the Anthropic stub answers the
 * Model access check (b10 saves an invented key the stub refuses).
 *
 *   browser-b3   leases and the queue of the api (task B3)
 *   browser-b4   the live view of an assistant's lease: Take over and Give back (task B4)
 *   browser-b7   a website's Sign in from Find jobs, listed on Account, the profile kept across
 *                leases and a restart, Forget all logins (task B7)
 *   browser-b10  LinkedIn as a job website: its security check pauses all LinkedIn work for a
 *                week, a second search does not open it and an application is blocked; its
 *                sign in page stops the search with no hand off (B10's guards, on a website)
 *   browser-b11  privacy and isolation: A's whole path (an assistant's run, its hand off, the live
 *                view, a sign in), B tries each of A's identifiers, and none of A's secrets in
 *                the stack's logs or Redis (task B11)
 *   browser-b12  the sign in hand off: the banner, the live view at the person's keyboard,
 *                I'm signed in, Cancel, and nobody watching (task B12b)
 *   browser-j15  Find jobs on the person's chosen websites: the four job websites by name and
 *                the invented one of tests/browser_pages/j15/, a permission per website, the
 *                interactive finder's search, the company page's posting, nothing submitted,
 *                pacing and the page cap (jobs J15)
 *   browser-j5   Find jobs on a website: progress over the event stream, the summary, the
 *                history, a second start refused, the schedule firing on the website, a never
 *                apply rule's posting stored skipped and out of the deck (jobs J5, O7's rule)
 *
 * A task of the module adds its spec as browser-b<n>.spec.ts and it runs here: the group
 * runs with this config, not a list of specs (ops/agent-test.sh --playwright -c
 * e2e/browser-all.config.ts against a stack started as below), and
 * .github/scripts/e2e_groups.py reads SPEC_PREFIX below to know which files that covers.
 *
 *   COMPOSE_PROFILES=browser HTTP_PORT=8097 docker compose -p jobapp-b7 -f compose.yml \
 *     -f tests/browser-pages.compose.yml -f tests/anthropic-stub.compose.yml up -d --build --wait
 *   docker compose -p jobapp-b7 -f compose.yml exec -T api alembic upgrade head
 *   E2E_CADDY_URL=http://127.0.0.1:8097 E2E_COMPOSE_PROJECT=jobapp-b7 \
 *     pnpm --dir web exec playwright test -c e2e/browser-all.config.ts
 */
const SPEC_PREFIX = "browser-";

if (!process.env.E2E_CADDY_URL)
  throw new Error("set E2E_CADDY_URL: this config runs against a live stack");
if (!process.env.E2E_COMPOSE_PROJECT)
  throw new Error(
    "set E2E_COMPOSE_PROJECT: the browser journeys reach browserd inside that stack",
  );

export default defineConfig({
  testDir: ".",
  testMatch: new RegExp(`/${SPEC_PREFIX}[\\w-]+\\.spec\\.ts$`),
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  forbidOnly: true,
  timeout: 120_000,
  expect: { timeout: 15_000 },
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_CADDY_URL,
    trace: "retain-on-failure",
    // The journeys fake the api by route, which a service worker would hide (pwa.spec.ts tests it).
    serviceWorkers: "block",
    ...devices["Desktop Chrome"],
  },
});
