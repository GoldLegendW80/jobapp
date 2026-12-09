import {
  expect,
  test,
  type BrowserContext,
  type Locator,
  type Page,
} from "@playwright/test";

import { waitForPostingDocuments } from "./apply-document-helpers";
import { atsFormsUrl, stub } from "./apply-helpers";
import { giveBackBrowser, takeOwnBrowser } from "./apply-a32-helpers";
import {
  CSRF,
  addPosting,
  caddyUrl,
  invented,
  signUp,
  waitForRender,
  type Person,
} from "./documents-helpers";
import { clearAttempts, newContext, watchErrors } from "./stack";

/**
 * Apply A13b against the real stack through Caddy plus the fake ATS forms server: Full auto. An
 * invented person with the consent, a base CV, a company cap that lets three applications go to
 * the one company of the invented postings (a cap of the person replaces Full auto's one per
 * company rule), and two postings on the plain fake Greenhouse forms (nothing a profile
 * leaves, no free text, so no check by model is needed), each with its CV and letter written by
 * the documents pipeline on the fake backend.
 *
 * The person turns Full auto on in Settings, Applications (what a Like then does is said first).
 * There is no rehearsal and no hold since the owner's answers of 2026-11-30: the first Like is
 * filled, checked, decided and submitted once, and the decision's `until` is its own time. A
 * second Like is cancelled right after its decision, on a phone by keyboard, before its submit
 * lease, and never reaches the fake. The fake holds exactly one accepted submission. Settings
 * names none of the removed fields (hold_s, hold_min_s, rehearsals, rehearsals_done).
 *
 * Locally, as apply-all.config.ts says (the fake forms compose file, AGENTS_FAKE_BACKEND=1 on
 * the worker, the stack's browser up with COMPOSE_PROFILES=browser), then:
 *   E2E_CADDY_URL=... E2E_ATS_FORMS_URL=... E2E_COMPOSE_PROJECT=... \
 *     pnpm --dir web exec playwright test -c e2e/apply-all.config.ts apply-a13.spec.ts
 */
// Two fills of about 100 s each and two submit leases of about 120 s each, one after the other
// on the one browser; no test waits for more than two fills and two leases.
test.describe.configure({ mode: "serial", timeout: 900_000 });
test.skip(!caddyUrl, "set E2E_CADDY_URL with the Compose stack running");

/** The fake forms server as the stack's browser reaches it (tests/ats-forms-stub.compose.yml). */
const STACK_FORMS = "http://atsforms:8080";
const KEY = `sk-ant-api03-e2egood${"Fa13".repeat(20)}Rn42`;
const PHONE = { width: 390, height: 844 };
const FILL_MS = 420_000;

let person: Person;
let context: BrowserContext;
let page: Page;
let errors: string[];
type Key = "submitted" | "cancelled";
/** The fake Greenhouse form of each posting (one job each), and what its title adds to the role. */
const FORMS: Record<Key, { job: string; suffix: string }> = {
  submitted: { job: "4012345", suffix: "" },
  cancelled: { job: "4012347", suffix: ", Controls" },
};
const KEYS = Object.keys(FORMS) as Key[];
const postings = Object.fromEntries(KEYS.map((key) => [key, ""])) as Record<
  Key,
  string
>;
const titles = Object.fromEntries(KEYS.map((key) => [key, ""])) as Record<
  Key,
  string
>;

async function postingOn(key: Key): Promise<string> {
  const title = person.posting.title + FORMS[key].suffix;
  titles[key] = title;
  const job = await addPosting(page.request, {
    ...person,
    posting: { ...person.posting, title },
  });
  const posting = (
    await stub.posting("greenhouse", "plain", FORMS[key].job)
  ).replace(atsFormsUrl ?? "", STACK_FORMS);
  const read = await page.request.get(`/api/jobs/${job}`);
  const { updated_at } = (await read.json()) as { updated_at: string };
  const patched = await page.request.patch(`/api/jobs/${job}`, {
    headers: CSRF,
    data: { url: posting, fit: 90, updated_at },
  });
  expect(patched.status()).toBe(200);
  const written = await page.request.post(`/api/jobs/${job}/documents/write`, {
    headers: CSRF,
    data: { kinds: ["cv", "letter"], script: "journey" },
  });
  expect(written.status()).toBe(202);
  await waitForPostingDocuments(page.request, job);
  return job;
}

const cardOf = (key: Key): Locator =>
  page.getByRole("article", { name: titles[key], exact: true });

async function like(keys: Key[]) {
  await page.goto("/jobs");
  for (const key of keys) {
    await page
      .getByRole("checkbox", {
        name: `Select ${titles[key]} at ${person.posting.company}`,
        exact: true,
      })
      .check();
  }
  const bar = page.getByRole("region", { name: "Bulk actions" });
  await bar.getByRole("button", { name: "Like", exact: true }).click();
  await expect(
    page
      .getByText(
        keys.length === 1
          ? "1 posting liked."
          : `${keys.length} postings liked.`,
      )
      .first(),
  ).toBeVisible();
  await page
    .getByRole("navigation", { name: "Main" })
    .getByRole("link", { name: /^Applications/ })
    .click();
  await expect(
    page.getByRole("heading", { level: 1, name: "Applications" }),
  ).toBeVisible();
}

async function applicationOf(key: Key) {
  const read = await page.request.get(
    `/api/applications?posting_id=${postings[key]}&limit=1`,
  );
  const { items } = (await read.json()) as {
    items: Array<{ id: string; state: string; mode: string }>;
  };
  return items[0] ?? { id: "", state: "absent", mode: "" };
}

const accepted = async () =>
  (await stub.submissions()).filter(
    (one) => one.ats === "greenhouse" && one.accepted,
  );

test.beforeAll(async ({ browser }) => {
  person = invented("a13");
  context = await newContext(browser);
  page = await context.newPage();
  errors = watchErrors(page);
});

test.afterAll(async () => {
  await context.close();
  clearAttempts([person.email]);
});

test("an invented person has the consent, a base CV, a company cap and two postings", async () => {
  await stub.reset();
  await signUp(page, person);
  const saved = await page.request.put("/api/me/model-credential", {
    headers: CSRF,
    data: { kind: "anthropic_api_key", secret: KEY },
  });
  expect(saved.status()).toBe(200);
  const caps = await page.request.get("/api/apply/caps");
  const { revision } = (await caps.json()) as { revision: string };
  const capped = await page.request.put("/api/apply/caps", {
    headers: CSRF,
    data: {
      items: [
        {
          label: person.posting.company,
          max_count: 3,
          window_days: 30,
          same_role_days: null,
        },
      ],
      revision,
    },
  });
  expect(capped.status()).toBe(200);
  const built = await page.request.post("/api/documents/base-cvs", {
    headers: CSRF,
    data: { from: "profile", script: "documents_base_journey" },
  });
  expect(built.status()).toBe(202);
  const base = ((await built.json()) as { base_cv: { id: string } }).base_cv;
  await waitForRender(page.request, base.id, 1);
  for (const key of KEYS) postings[key] = await postingOn(key);
});

test("Full auto is turned on in Settings after it says what a Like then does, and no hold or rehearsal setting is left", async () => {
  const before = await page.request.get("/api/apply/settings");
  const { min_fit } = (await before.json()) as { min_fit: number };
  await page.goto("/settings/applications");
  const review = page.getByRole("radio", { name: "Review first" });
  await expect(review).toBeChecked();
  const full = page.getByRole("radio", { name: "Full auto" });
  await expect(full).toBeEnabled();
  await review.focus();
  // The radio group selects the radio the arrow reaches while the key is still down.
  await page.keyboard.down("ArrowDown");
  await expect(full).toBeChecked();
  await page.keyboard.up("ArrowDown");
  const panel = page.getByRole("region", { name: "Turn on Full auto" });
  await expect(panel).toContainText(
    `The app will submit applications for you when a posting's fit is at least ${min_fit}, as soon as each form is filled and checked, from your first Like, and never more than one application per company in 30 days.`,
  );
  await expect(panel).not.toContainText("rehearsal");
  await panel.getByRole("button", { name: "Turn on Full auto" }).click();
  await expect(page.getByText("Full auto is on.").first()).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Full auto is on" }),
  ).toBeVisible();
  await expect(
    page.getByRole("textbox", { name: "Hold length in minutes" }),
  ).toHaveCount(0);

  const settings = await page.request.get("/api/apply/settings");
  const read = (await settings.json()) as Record<string, unknown>;
  expect(read).toMatchObject({ mode_after_like: "full_auto" });
  for (const removed of [
    "hold_s",
    "hold_min_s",
    "rehearsals",
    "rehearsals_done",
  ]) {
    expect(read).not.toHaveProperty(removed);
  }
});

test("the first Like is decided and submitted exactly once, with no rehearsal and no hold", async () => {
  await like(["submitted"]);
  await expect
    .poll(async () => (await applicationOf("submitted")).state, {
      timeout: FILL_MS,
    })
    .toBe("submitted");
  const sent = await accepted();
  expect(sent.map((one) => [one.job, one.variant])).toEqual([
    [FORMS.submitted.job, "plain"],
  ]);
  const status = await page.request.get(`/api/jobs/${postings.submitted}`);
  expect(((await status.json()) as { status: string }).status).toBe("applied");
  const read = await page.request.get(
    `/api/applications?posting_id=${postings.submitted}&limit=1`,
  );
  const { items } = (await read.json()) as {
    items: Array<{ id: string; state: string; mode: string }>;
  };
  expect(items[0]).toMatchObject({ state: "submitted", mode: "full_auto" });
  const detail = await page.request.get(`/api/applications/${items[0]!.id}`);
  const { events } = (await detail.json()) as {
    events: Array<{ at: string; kind: string; data: Record<string, unknown> }>;
  };
  const decided = events.find(
    (one) => one.kind === "decision" && one.data.outcome === "held",
  );
  const clicks = events.filter((one) => one.kind === "click");
  expect(decided).toBeTruthy();
  expect(clicks).toHaveLength(1);
  // No hold: the decision's `until` is its own time, and the click came after it.
  expect(Date.parse(String(decided!.data.until))).toBe(Date.parse(decided!.at));
  expect(Date.parse(clicks[0]!.at)).toBeGreaterThanOrEqual(
    Date.parse(String(decided!.data.until)),
  );
  expect(events.map((one) => one.kind)).not.toContain("rehearsal_yes");

  const today = page.getByRole("region", { name: "Full auto today" });
  await expect(today).toContainText("1 submitted", { timeout: 60_000 });
});

test("a Like cancelled right after its decision, on a phone by keyboard, never reaches the fake", async () => {
  await like(["cancelled"]);
  await page.setViewportSize(PHONE);
  const card = cardOf("cancelled");
  // The fill holds the browser: the person's own session then keeps the submit lease out.
  await expect
    .poll(async () => (await applicationOf("cancelled")).state, {
      timeout: FILL_MS,
    })
    .toBe("filling");
  await takeOwnBrowser(page.request);
  await expect
    .poll(async () => (await applicationOf("cancelled")).state, {
      timeout: FILL_MS,
    })
    .toBe("held");
  await expect(card).toContainText(
    "Full auto checks everything once more, then submits it now.",
    { timeout: FILL_MS },
  );
  const width = await page.evaluate(() => ({
    page: document.documentElement.scrollWidth,
    view: window.innerWidth,
  }));
  expect(width.page).toBeLessThanOrEqual(width.view);

  await card.getByRole("button", { name: "Cancel application" }).focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("alertdialog");
  await expect(dialog).toContainText(
    "Nothing is sent if the app has not started submitting.",
  );
  await dialog.getByRole("button", { name: "Cancel the application" }).focus();
  await page.keyboard.press("Enter");
  await expect(
    page.getByText("Cancelled. Nothing was sent.").first(),
  ).toBeVisible();
  await expect(card).toHaveCount(0);
  await giveBackBrowser(page.request);
  expect(await applicationOf("cancelled")).toMatchObject({
    state: "cancelled",
    mode: "full_auto",
  });
  // One more apply tick (30 s) after the browser is free: still nothing of this job.
  await page.waitForTimeout(31_000);
  expect(await applicationOf("cancelled")).toMatchObject({
    state: "cancelled",
  });
  const sent = await accepted();
  expect(sent.map((one) => one.job)).toEqual([FORMS.submitted.job]);
  expect(sent.filter((one) => one.job === FORMS.cancelled.job)).toEqual([]);
  await page.setViewportSize({ width: 1280, height: 800 });
});

test("no page error was logged", () => {
  expect(errors).toEqual([]);
});
