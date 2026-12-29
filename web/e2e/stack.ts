/**
 * Helpers of the journeys that run against the real stack through Caddy (invites.spec.ts,
 * users.spec.ts): the operator CLI link, sign in and out, a second browser, screenshots in
 * light and dark at desktop and 375px, and creating a link from the admin area.
 */
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  expect,
  type Browser,
  type ConsoleMessage,
  type Locator,
  type Page,
} from "@playwright/test";

const here = path.dirname(fileURLToPath(import.meta.url));
export const root = path.resolve(here, "../..");
export const caddyUrl = process.env.E2E_CADDY_URL;
export const LINK = /\/(invite|reset)\/[A-Za-z0-9_-]{43}/;

/** A one-time link from the operator CLI, as a path to open on the base URL. */
export function cliLink(email: string): string {
  const output = process.env.E2E_ADMIN_VIA_DEPLOY
    ? execFileSync(path.join(root, "deploy.sh"), ["admin", "create", email], {
        cwd: root,
        encoding: "utf8",
        stdio: ["ignore", "pipe", "inherit"],
      })
    : execFileSync(
        "docker",
        [
          "compose",
          "-p",
          process.env.E2E_COMPOSE_PROJECT ?? "jobapp",
          "-f",
          "compose.yml",
          "exec",
          "-T",
          "api",
          "python",
          "-m",
          "app.identity.cli",
          "create-admin",
          email,
          "--base-url",
          caddyUrl ?? "",
        ],
        { cwd: root, encoding: "utf8" },
      );
  const match = LINK.exec(/https?:\/\/\S+/.exec(output)?.[0] ?? "");
  if (!match) throw new Error("the CLI printed no link");
  return match[0];
}

/**
 * Import a profile export for an account through the api's CLI (`python -m app.profile.cli
 * import`): in the local Compose project, or on the Jetson over ssh (E2E_ADMIN_VIA_DEPLOY,
 * DEPLOY_HOST, DEPLOY_DIR). Only made up e2e data goes in this way.
 */
export function cliImportProfile(email: string, document: unknown): string {
  if (!/^[a-z0-9.@-]+$/.test(email))
    throw new Error(`refusing to import a profile for ${email}`);
  const input = JSON.stringify(document);
  if (process.env.E2E_ADMIN_VIA_DEPLOY) {
    const dir = (process.env.DEPLOY_DIR ?? "jobapp").replace(/^~\//, "");
    if (!/^[A-Za-z0-9._/-]+$/.test(dir))
      throw new Error(`refusing DEPLOY_DIR ${dir}`);
    return execFileSync(
      "ssh",
      [
        "-o",
        "BatchMode=yes",
        process.env.DEPLOY_HOST ?? "jetson",
        `cd ${dir} && docker compose -f compose.yml exec -T api python -m app.profile.cli import --email ${email} --file -`,
      ],
      { encoding: "utf8", input },
    );
  }
  return execFileSync(
    "docker",
    [
      "compose",
      "-p",
      process.env.E2E_COMPOSE_PROJECT ?? "jobapp",
      "-f",
      "compose.yml",
      "exec",
      "-T",
      "api",
      "python",
      "-m",
      "app.profile.cli",
      "import",
      "--email",
      email,
      "--file",
      "-",
    ],
    { cwd: root, encoding: "utf8", input },
  );
}

/**
 * Delete the sign in attempts recorded for these emails, so the next spec or a rerun within 15
 * minutes is not throttled by this one: every local browser reaches the api from one address
 * (Caddy's peer), and every browser of the Mac from one address through Funnel, which allows
 * 20 failures per 15 minutes. On a local scratch stack it deletes every row of the emails; on the
 * Jetson (E2E_ADMIN_VIA_DEPLOY) it runs `./deploy.sh admin unlock <email>`, which deletes their
 * failures in the window (tests/e2e_jetson.sh removes the rest at the end). Returns how many rows
 * went, or undefined when there is no stack to clean.
 */
export function clearAttempts(emails: string[]): number | undefined {
  for (const email of emails)
    if (!/^[a-z0-9.@-]+$/.test(email))
      throw new Error(`refusing to clear attempts of ${email}`);
  // An afterAll whose beforeAll failed passes no one, and `in ()` is a syntax error in SQL.
  if (emails.length === 0) return 0;
  if (process.env.E2E_ADMIN_VIA_DEPLOY) {
    let removed = 0;
    for (const email of emails) {
      const output = execFileSync(
        path.join(root, "deploy.sh"),
        ["admin", "unlock", email],
        { cwd: root, encoding: "utf8", stdio: ["ignore", "pipe", "inherit"] },
      );
      removed += Number(/removed (\d+)/.exec(output)?.[1] ?? Number.NaN);
    }
    console.log(
      `   unlocked ${emails.join(", ")}: ${removed} failed attempt(s)`,
    );
    return removed;
  }
  if (!process.env.E2E_COMPOSE_PROJECT) return undefined;
  const list = emails.map((email) => `'${email}'`).join(", ");
  const output = execFileSync(
    "docker",
    [
      "compose",
      "-p",
      process.env.E2E_COMPOSE_PROJECT,
      "-f",
      "compose.yml",
      "exec",
      "-T",
      "db",
      "sh",
      "-c",
      'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "$0"',
      `with gone as (delete from login_attempts where email in (${list}) returning 1) select count(*) from gone`,
    ],
    { cwd: root, encoding: "utf8" },
  );
  return Number(output.trim());
}

/** Answers the journeys expect, as the browser logs them: [status, url pattern]. */
const EXPECTED: Array<[number, RegExp]> = [
  [401, /\/api\/auth\/(me|login)/],
  [404, /\/api\/auth\/invites\//],
  [409, /\/api\/admin\/invites/],
  // The account page asks for the model credential; none saved is a 404 (agents A1).
  [404, /\/api\/me\/model-credential$/],
  // Find jobs' sources editor asks whether an address is a company job board; a plain
  // website is a 422, read as "add it as a website" (audit chapter 1, #746).
  [422, /\/api\/jobs\/boards\/detect$/],
];

/** Console errors, except the browser's own lines for answers the journey expects. */
export function watchErrors(page: Page, also: Array<[number, RegExp]> = []) {
  const errors: string[] = [];
  const expected = [...EXPECTED, ...also];
  page.on("console", (msg: ConsoleMessage) => {
    if (msg.type() !== "error") return;
    const text = `${msg.text()} @ ${msg.location().url}`;
    if (
      expected.some(
        ([status, url]) =>
          text.includes(`status of ${status}`) && url.test(text),
      )
    )
      return;
    errors.push(text);
  });
  page.on("pageerror", (err) => errors.push(`pageerror: ${err.message}`));
  return errors;
}

const VIEWPORTS = [
  { name: "desktop", width: 1280, height: 800 },
  { name: "mobile", width: 375, height: 812 },
] as const;
const SCHEMES = ["light", "dark"] as const;

export type Shots = (
  page: Page,
  name: string,
  fullPage?: boolean,
  /** run before each screenshot, after the resize (a viewport shot scrolls its subject in) */
  prepare?: () => Promise<void>,
) => Promise<void>;

async function screenshotReady(page: Page): Promise<void> {
  await page.evaluate(async () => {
    await document.fonts.ready;
    const images = Array.from(document.images).filter(
      (image) => image.getClientRects().length > 0,
    );
    // Full-page capture does not bring lazy images below the viewport into view.
    for (const image of images) image.loading = "eager";
    await Promise.all(images.map((image) => image.decode()));
  });
  let previous = "";
  await expect
    .poll(
      async () => {
        const layout = await page.evaluate(() =>
          JSON.stringify([
            document.documentElement.scrollWidth,
            document.documentElement.scrollHeight,
            ...Array.from(document.images, (image) => {
              const { x, y, width, height } = image.getBoundingClientRect();
              return [x, y, width, height];
            }),
          ]),
        );
        const stable = layout === previous;
        previous = layout;
        return stable;
      },
      { message: "Screenshot image layout is stable" },
    )
    .toBe(true);
}

/**
 * A wide screen scrolls the page inside the frame's panel, which a full page capture cannot see:
 * while `on`, the frame grows with the page and the window scrolls it, as on a phone.
 */
async function panelInFlow(page: Page, on: boolean): Promise<void> {
  await page.evaluate((on) => {
    document.getElementById("e2e-panel-in-flow")?.remove();
    if (!on) return;
    const style = document.createElement("style");
    style.id = "e2e-panel-in-flow";
    style.textContent =
      ":has(> [data-scroll-panel]) { height: auto !important; min-height: 100dvh; } [data-scroll-panel] { overflow: visible !important; }";
    document.head.append(style);
  }, on);
}

/**
 * One screenshot per viewport and colour scheme into tasks/evidence/<E2E_EVIDENCE or the
 * default>, each checked for horizontal overflow, then back to desktop light. Files are named
 * <E2E_SHOT_PREFIX><name>-<viewport>-<scheme>.png, with {spec} in the prefix replaced by `spec`,
 * so specs sharing one evidence folder never overwrite each other.
 */
export function makeShots(defaultEvidence: string, spec = ""): Shots {
  const evidence = path.join(
    root,
    "tasks/evidence",
    process.env.E2E_EVIDENCE ?? defaultEvidence,
  );
  const prefix = (process.env.E2E_SHOT_PREFIX ?? "").replace("{spec}", spec);
  return async (page, name, fullPage = true, prepare) => {
    fs.mkdirSync(evidence, { recursive: true });
    for (const viewport of VIEWPORTS) {
      await page.setViewportSize({
        width: viewport.width,
        height: viewport.height,
      });
      for (const scheme of SCHEMES) {
        await page.emulateMedia({ colorScheme: scheme });
        await screenshotReady(page);
        const overflow = await page.evaluate(() => {
          const panel = document.querySelector("[data-scroll-panel]");
          return Math.max(
            document.documentElement.scrollWidth -
              document.documentElement.clientWidth,
            panel ? panel.scrollWidth - panel.clientWidth : 0,
          );
        });
        expect(overflow, `${name} ${viewport.name} ${scheme}`).toBe(0);
        await prepare?.();
        if (fullPage) await panelInFlow(page, true);
        try {
          await page.screenshot({
            path: path.join(
              evidence,
              `${prefix}${name}-${viewport.name}-${scheme}.png`,
            ),
            fullPage,
            animations: "disabled",
          });
        } finally {
          if (fullPage) await panelInFlow(page, false);
        }
      }
    }
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.emulateMedia({ colorScheme: "light" });
  };
}

export async function setPassword(page: Page, password: string, name?: string) {
  if (name !== undefined) await page.getByLabel("Name").fill(name);
  await page.getByLabel(/^(New password|Password)$/).fill(password);
  await page.getByLabel("Confirm password", { exact: true }).fill(password);
  await page
    .getByRole("button", { name: /Create account|Save password/ })
    .click();
  await finishWelcome(page);
  await expect(page).toHaveURL(/\/overview$/);
  // The Overview is the home; the journeys go on from Jobs, the home before it.
  await page.goto("/jobs");
}

/**
 * A new member with an empty profile must finish the first login wizard before any other page
 * opens (owner, 2026-11-30): wait for the app's decision (`data-onboarding` on the root element,
 * "welcome" while the wizard holds the person) and, when it holds this one, finish the wizard
 * through its own route (Start, on an empty profile: no website, so no search starts), then open
 * the home page, so the journey goes on from there as before.
 */
export async function finishWelcome(page: Page) {
  const root = page.locator("html[data-onboarding]");
  await expect(root).toHaveCount(1);
  if ((await root.getAttribute("data-onboarding")) !== "welcome") return;
  await expect(page).toHaveURL(/\/welcome$/);
  const done = await page.request.post(
    "/api/opportunities/onboarding/complete",
    {
      headers: { "X-Requested-With": "jobapp" },
    },
  );
  expect(done.status(), await done.text()).toBe(200);
  expect(((await done.json()) as { sweep: string }).sweep).toBe("no_websites");
  await page.goto("/overview");
  await expect(root).toHaveAttribute("data-onboarding", "stay");
}

export async function signIn(page: Page, email: string, password: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

export const menuButton = (page: Page, name: string) =>
  page.getByRole("button", { name: `Account menu, ${name}` });

export async function signOut(page: Page, name: string) {
  await menuButton(page, name).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
}

export async function newContext(browser: Browser) {
  const context = await browser.newContext({ baseURL: caddyUrl });
  await context.grantPermissions(["clipboard-read", "clipboard-write"], {
    origin: caddyUrl,
  });
  return context;
}

/** The newest invite row for an email (the list is newest first). */
export const rowFor = (page: Page, email: string): Locator =>
  page
    .getByRole("table", { name: "Invites, newest first" })
    .getByRole("row")
    .filter({ hasText: email })
    .first();

/** Create a link from the dialog; returns the full link as shown. */
export async function createLink(
  page: Page,
  email: string,
  kind: "invite" | "reset",
  shot?: { shots: Shots; name: string },
): Promise<string> {
  await page.getByRole("button", { name: "Invite someone" }).click();
  const dialog = page.getByRole("dialog", { name: "Invite someone" });
  await dialog.getByLabel("Email").fill(email);
  await dialog.getByLabel("Link").selectOption(kind);
  if (kind === "invite") await dialog.getByLabel("Role").selectOption("member");
  else await expect(dialog.getByLabel("Role")).toHaveCount(0);
  await dialog.getByRole("button", { name: "Create link" }).click();
  const result = page.getByRole("dialog", {
    name: kind === "invite" ? "Invite link ready" : "Reset link ready",
  });
  await expect(result).toBeVisible();
  await expect(result).toContainText("shown only once");
  await expect(result).toContainText(
    kind === "invite" ? "expires in 7 days" : "expires in 1 hour",
  );
  const field = result.getByLabel(
    kind === "invite" ? "Invite link" : "Reset link",
  );
  const link = await field.inputValue();
  // Built from the origin the admin is on, whatever host that is.
  const origin = await page.evaluate(() => window.location.origin);
  expect(link.startsWith(`${origin}/${kind}/`)).toBe(true);
  expect(LINK.test(new URL(link).pathname)).toBe(true);

  await result.getByRole("button", { name: "Copy link" }).click();
  await expect(result.getByRole("button", { name: "Copied" })).toBeVisible();
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  expect(copied).toBe(link);
  if (shot) await shot.shots(page, shot.name, false);
  await result.getByRole("button", { name: "Done" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  // Shown once: nowhere on the page any more.
  await expect(page.locator("body")).not.toContainText(new URL(link).pathname);
  return link;
}

/**
 * Opens one part of a page split into parts (Settings, Admin, an agent: `Parts` of
 * components/blocks): from 640 px wide only the open part shows, so a journey names the part
 * before it reaches what is in it.
 */
export async function openPart(page: Page, name: string) {
  // Below 640 px every part shows, one under the other, and the list is hidden.
  if ((page.viewportSize()?.width ?? 1280) < 640) return;
  await page
    .locator("nav[aria-label$=' parts'], nav[aria-label='Categories']")
    .getByRole("button", { name: new RegExp(`^${name}`) })
    .click();
}
