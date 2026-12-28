import fs from "node:fs";
import path from "node:path";

import {
  expect,
  test,
  type BrowserContext,
  type Locator,
  type Page,
} from "@playwright/test";

import {
  CSRF,
  caddyUrl,
  invented,
  signUp,
  type Person,
} from "./documents-helpers";
import { makePdf } from "./ingestion-pdf";
import {
  clearAttempts,
  makeShots,
  newContext,
  root,
  signIn,
  signOut,
  watchErrors,
} from "./stack";

/**
 * Opportunities O5 against the real stack through Caddy: the first login wizard. An invented
 * admin (the owner's kind of account) with a filled profile signs up: never sent to the wizard,
 * no "Finish setting up". The admin invites two invented members, N and B. N accepts at phone
 * width (375 px) and lands on /welcome; by keyboard only (focus, typing, Space on the choices,
 * Enter on the buttons) N uploads an invented CV (a PDF written by ./ingestion-pdf.ts from
 * api/tests/documents/fixtures/upload_morgan.txt) through the CV upload panel, agrees to what is
 * sent, sees it converted on the fake model backend, then fills the roles and why N looks, the
 * places, the contracts, the notice period (an offered answer), the earliest start and the work
 * authorisation; Back shows every value typed. N's account is then given skills. A reload, a fresh visit of /welcome and a
 * second device (a new browser context signed in as N) open the step left, since the steps
 * passed are kept in the profile. N skips Websites to search, the pay is "Rather not say", Full
 * auto points to Application settings and cannot be chosen here, and "Start" on the summary,
 * which warns that the list is empty, opens Find jobs with the sentence that asks to add
 * websites, and starts no sweep: N has no website. The profile holds the
 * answers, its Answers section complete, and apply's mode is still Review first. Signing in again lands on the home page with
 * no card. Person B, beside N, gets the wizard and cannot leave it (owner, 2026-11-30): no "Skip
 * for now", no link, any page of the app sends B back with the page kept in `next`, signing in
 * again opens it again, and Model access, required, opens whatever the address asks while no
 * credential is saved; B has no website either, so B's Start ends the wizard the same way. No
 * screen shows a dash.
 *
 * Locally, as opportunities-all.config.ts says (AGENTS_FAKE_BACKEND=1 on the worker), then:
 *   E2E_CADDY_URL=... E2E_ATS_FORMS_URL=... E2E_COMPOSE_PROJECT=... \
 *     pnpm --dir web exec playwright test -c e2e/opportunities-all.config.ts opportunities-o5.spec.ts
 */
test.describe.configure({ mode: "serial" });
test.skip(!caddyUrl, "set E2E_CADDY_URL with the Compose stack running");

const DASH = /[‒–—―]| - /;
const KEY = `sk-ant-api03-e2egood${"Dn9x".repeat(20)}Rn42`;
const PASSWORD = "Wizard-journey-2026!";
const FILE = "morgan-exampleton-cv.pdf";
const LINES = fs
  .readFileSync(
    path.join(root, "api/tests/documents/fixtures/upload_morgan.txt"),
    "utf8",
  )
  .trimEnd()
  .split("\n");
const shotsAt = makeShots("opportunities-o5", "o5");
/** The screenshots (both widths, both schemes, no sideways scroll), then back to the phone. */
async function shots(page: Page, name: string) {
  await shotsAt(page, name);
  await page.setViewportSize({ width: 375, height: 740 });
}

type State = {
  open_wizard: boolean;
  show_card: boolean;
  completed_at: string | null;
  passed: string[];
};

/** The skills N is given ("Python, agents, LLM evaluation"). */
const SKILLS = {
  years_experience: null,
  have: [
    { name: "python", terms: ["python"] },
    { name: "agents", terms: ["agent", "agents"] },
    { name: "llm", terms: ["llm", "evaluation"] },
  ],
  adjacent: [],
  none: [],
  gates: [],
};
// With an empty list of websites, Start ends the wizard without a sweep, says why and opens
// Find jobs on the list (product audit, chapter 1, 2026-11-04).
const NO_WEBSITES =
  "Your list of websites is empty. Add a few, then start your first search.";
const WHY = "I want to ship assistants that a small team can trust.";

let admin: Person;
let adminContext: BrowserContext;
let adminPage: Page;
const run = `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
const N = { email: `e2e-o5-new-${run}@example.org`, name: "Robin Sampleton" };
const B = {
  email: `e2e-o5-other-${run}@example.org`,
  name: "Alex Placeholder",
};
let contextN: BrowserContext;
let pageN: Page;
let contextB: BrowserContext;
let pageB: Page;
let errors: string[];

async function noDash(page: Page) {
  const text = await page.evaluate(() => document.body.innerText);
  expect(text).not.toMatch(DASH);
}

async function stateOf(page: Page): Promise<State> {
  const read = await page.request.get("/api/opportunities/onboarding");
  expect(read.status()).toBe(200);
  return (await read.json()) as State;
}

/** Replace one section of the signed in person's profile, from its current revision. */
async function putSection(
  page: Page,
  section: string,
  change: (stored: Record<string, unknown>) => Record<string, unknown>,
) {
  const read = await page.request.get("/api/profile");
  const profile = (await read.json()) as {
    revision: number;
    sections: Record<string, Record<string, unknown> | null>;
  };
  const saved = await page.request.put(`/api/profile/${section}`, {
    headers: CSRF,
    data: {
      base_revision: profile.revision,
      data: change(profile.sections[section] ?? {}),
    },
  });
  expect(saved.status(), await saved.text()).toBe(200);
}

async function invite(email: string): Promise<string> {
  const made = await adminPage.request.post("/api/admin/invites", {
    headers: CSRF,
    data: { email },
  });
  expect(made.status()).toBe(201);
  return ((await made.json()) as { path: string }).path;
}

/** Accept the invite on `page` and wait for the app's first login decision. */
async function accept(page: Page, link: string, name: string) {
  await page.goto(link);
  await page.getByLabel("Name").fill(name);
  await page.getByLabel(/^(New password|Password)$/).fill(PASSWORD);
  await page.getByLabel("Confirm password", { exact: true }).fill(PASSWORD);
  await page.getByLabel("Confirm password", { exact: true }).press("Enter");
  await expect(page.locator("html[data-onboarding]")).toHaveCount(1);
}

async function press(target: Locator, key: "Enter" | "Space") {
  await target.focus();
  await target.press(key);
}

const step = (page: Page, number: number) =>
  expect(
    page.getByRole("heading", {
      level: 2,
      name: new RegExp(`^Step ${number} of 10`),
    }),
  ).toBeVisible();
const next = (page: Page) =>
  press(page.getByRole("button", { name: /^Next/ }), "Enter");
const back = (page: Page) =>
  press(page.getByRole("button", { name: /Back/ }), "Enter");

test.beforeAll(async ({ browser }) => {
  admin = invented("o5");
  adminContext = await newContext(browser);
  adminPage = await adminContext.newPage();
  contextN = await newContext(browser);
  pageN = await contextN.newPage();
  await pageN.setViewportSize({ width: 375, height: 740 });
  errors = watchErrors(pageN);
  contextB = await newContext(browser);
  pageB = await contextB.newPage();
});

test.afterAll(async () => {
  await Promise.all([adminContext.close(), contextN.close(), contextB.close()]);
  clearAttempts([admin.email, N.email, B.email]);
});

test("an admin with a filled profile is never sent to the wizard", async () => {
  await signUp(adminPage, admin);
  await expect(adminPage.locator("html[data-onboarding]")).toHaveAttribute(
    "data-onboarding",
    "stay",
  );
  await adminPage.reload();
  await expect(
    adminPage.getByRole("heading", { level: 1, name: "Jobs" }),
  ).toBeVisible();
  await expect(adminPage).toHaveURL(/\/jobs$/);
  expect(await stateOf(adminPage)).toMatchObject({
    open_wizard: false,
    show_card: false,
  });
  await expect(
    adminPage.getByRole("region", { name: "Finish setting up" }),
  ).toHaveCount(0);
});

test("wizard route variants stay put, and the wizard keeps its member", async ({
  browser,
}) => {
  for (const [index, pathname] of ["/Welcome", "/%57elcome"].entries()) {
    const context = await newContext(browser);
    const email = `e2e-o5-path-${index}-${run}@example.org`;
    try {
      const page = await context.newPage();
      const pathErrors = watchErrors(page);
      await accept(page, await invite(email), "Example Member");
      await page.evaluate(() => {
        window.sessionStorage.clear();
      });
      const path = `${pathname}?${new URLSearchParams({ next: pathname, step: "profile" })}#upload`;
      await page.goto(path);
      await expect(
        page.getByRole("heading", { level: 1, name: "Welcome" }),
      ).toBeVisible();
      expect(
        new URL(page.url()).pathname +
          new URL(page.url()).search +
          new URL(page.url()).hash,
      ).toBe(path);
      await expect(page.locator("html")).toHaveAttribute(
        "data-onboarding",
        "welcome",
      );
      await shots(page, `wizard-path-${index}`);
      await expect(
        page.getByRole("button", { name: "Skip for now" }),
      ).toHaveCount(0);
      await page.goto("/jobs");
      // The wizard keeps the page asked for, to open it once the wizard ends (nextPage).
      await expect(page).toHaveURL(/\/welcome\?next=%2Fjobs$/);
      expect(pathErrors).toEqual([]);
    } finally {
      clearAttempts([email]);
      await context.close();
    }
  }
});

test("a new member lands on the wizard and imports an invented CV in step 2", async () => {
  await accept(pageN, await invite(N.email), N.name);
  await expect(pageN).toHaveURL(/\/welcome$/);
  await step(pageN, 1);
  // Model access is required: no Skip, and Next waits for a saved credential.
  await expect(
    pageN.getByRole("button", { name: "Skip this step" }),
  ).toHaveCount(0);
  await expect(pageN.getByRole("button", { name: /^Next/ })).toBeDisabled();
  await noDash(pageN);
  const saved = await pageN.request.put("/api/me/model-credential", {
    headers: CSRF,
    data: { kind: "anthropic_api_key", secret: KEY },
  });
  expect(saved.status()).toBe(200);
  // Saved through its route: the wizard opened again counts it, and opens past it.
  await pageN.reload();
  await step(pageN, 2);
  await shots(pageN, "step-1");

  // One place for every file; the first PDF or Word file is the CV, without a click.
  await pageN.getByTestId("document-files").setInputFiles({
    name: FILE,
    mimeType: "application/pdf",
    buffer: makePdf([{ lines: LINES }]),
  });
  await expect(pageN.getByText("Your CV", { exact: true })).toBeVisible();
  await expect(pageN.getByTestId("upload-result")).toContainText(
    "is ready to edit",
    {
      timeout: 120_000,
    },
  );

  // A LinkedIn export or a pasted text: stored and read from the step itself (#484), up to the
  // estimate; the run is not started here (it would ask the model).
  await pageN
    .getByLabel("Or paste a text")
    .fill("Robin Sampleton, data engineer at Example Robotics since 2023.");
  await pageN.getByRole("button", { name: "Add this text" }).click();
  const read = pageN.getByRole("region", {
    name: "Read them into your profile",
  });
  await press(read.getByRole("button", { name: "Select all" }), "Enter");
  const estimate = read.getByRole("region", { name: "Before the run starts" });
  await expect(
    estimate.getByRole("button", { name: /^Complete my profile \(about/ }),
  ).toBeVisible({ timeout: 60_000 });
  await press(
    estimate.getByRole("button", { name: "What is read, and the limits" }),
    "Enter",
  );
  await expect(estimate.getByTestId("estimate")).toBeVisible();
  await noDash(pageN);
  // Leaving the selection starts nothing.
  await press(
    read.getByRole("button", { name: "Clear the selection" }),
    "Enter",
  );
  await expect(estimate).toBeHidden();
  await next(pageN);
});

// Step 3 builds the profile with the model: never started here (it would ask the model).
test("step 3 can be skipped, steps 4 to 7 by keyboard, and Back keeps every value", async () => {
  await step(pageN, 3);
  await expect(
    pageN.getByRole("button", { name: "Build my profile" }),
  ).toBeVisible();
  await noDash(pageN);
  await press(pageN.getByRole("button", { name: "Skip this step" }), "Enter");
  await step(pageN, 4);
  await expect(
    pageN.getByRole("button", { name: "Skip this step" }),
  ).toHaveCount(0);
  await pageN.getByLabel("Roles").focus();
  await pageN.keyboard.type("AI engineer, Applied AI engineer");
  await pageN.getByLabel("Why you are looking").focus();
  await pageN.keyboard.type(WHY);
  await press(pageN.getByRole("button", { name: "Advanced" }), "Enter");
  await press(pageN.getByRole("checkbox", { name: "Senior" }), "Space");
  await noDash(pageN);
  await next(pageN);

  await step(pageN, 5);
  await pageN.getByLabel("Places").focus();
  await pageN.keyboard.type("Paris");
  await press(pageN.getByRole("radio", { name: "Hybrid" }), "Space");
  await noDash(pageN);
  await next(pageN);

  await step(pageN, 6);
  await back(pageN);
  await step(pageN, 5);
  await expect(pageN.getByLabel("Places")).toHaveValue("Paris");
  await expect(pageN.getByRole("radio", { name: "Hybrid" })).toBeChecked();
  await back(pageN);
  await step(pageN, 4);
  await expect(pageN.getByLabel("Roles")).toHaveValue(
    "AI engineer, Applied AI engineer",
  );
  await expect(pageN.getByLabel("Why you are looking")).toHaveValue(WHY);
  await expect(pageN.getByRole("checkbox", { name: "Senior" })).toBeChecked();
  await next(pageN);
  await step(pageN, 5);
  await next(pageN);

  // Websites to search: the list, its examples, and what an address can be.
  await step(pageN, 6);
  await expect(
    pageN.getByRole("button", { name: "Add LinkedIn", exact: true }),
  ).toBeVisible();
  // One click for the known job websites and the two feeds (audit chapter 2, A1).
  await expect(
    pageN.getByRole("button", { name: "Add the recommended websites" }),
  ).toBeVisible();
  await expect(pageN.getByText(/A company job board, like/)).toBeVisible();
  await noDash(pageN);
  await shots(pageN, "step-4");
  await press(pageN.getByRole("button", { name: "Skip this step" }), "Enter");

  await step(pageN, 7);
  // One group of contracts, Freelance mission its last box (audit chapter 2).
  await expect(
    pageN.getByRole("group", { name: "Contracts (choose any)" }),
  ).toBeVisible();
  await expect(pageN.getByText("Freelance work")).toHaveCount(0);
  await press(
    pageN.getByRole("checkbox", { name: "Freelance mission" }),
    "Space",
  );
  await press(pageN.getByRole("checkbox", { name: "Permanent" }), "Space");
  // The answers forms ask: none chosen for N, one offered in a click.
  await expect(pageN.getByLabel("Notice period")).toHaveValue("");
  await press(
    pageN.getByRole("button", { name: "Notice period: 1 month" }),
    "Enter",
  );
  await pageN.getByLabel("Earliest start").focus();
  await pageN.keyboard.type("January 2027");
  await pageN.getByLabel("Country or region").focus();
  await pageN.keyboard.type("France");
  await press(
    pageN
      .getByRole("group", { name: "May you work there?" })
      .getByRole("radio", { name: "Yes" }),
    "Space",
  );
  await press(
    pageN
      .getByRole("group", { name: "Do you need a visa sponsorship?" })
      .getByRole("radio", { name: "No" }),
    "Space",
  );
  await noDash(pageN);
  await shots(pageN, "step-5");
  await next(pageN);
  await step(pageN, 8);
});

test("a reload, a fresh visit of /welcome and another device open the step left", async ({
  browser,
}) => {
  // The account's skills.
  await putSection(pageN, "skills", () => SKILLS);
  // Jobs J21: N unticks Anywhere on the web too, so her list is really empty.
  await putSection(pageN, "search", (stored) => ({
    ...stored,
    web_search: false,
  }));
  await pageN.reload();
  await step(pageN, 8);
  await pageN.goto("/welcome");
  await step(pageN, 8);
  expect((await stateOf(pageN)).passed).toEqual([
    "profile",
    "looking",
    "where",
    "work",
  ]);
  // Another device: the steps passed are in the profile, not in a browser.
  const other = await newContext(browser);
  try {
    const page = await other.newPage();
    await signIn(page, N.email, PASSWORD);
    // Not finished: signing in opens the wizard, at the step left.
    await expect(page).toHaveURL(/\/welcome$/);
    await step(page, 8);
  } finally {
    await other.close();
  }
});

test("pay, how the app applies, the summary, and Start opens Find jobs on an empty list", async () => {
  await press(pageN.getByRole("checkbox", { name: "Rather not say" }), "Space");
  await noDash(pageN);
  await next(pageN);

  await step(pageN, 9);
  const full = pageN.getByRole("radio", { name: /Full auto/ });
  await expect(full).toBeDisabled();
  await expect(full).not.toBeChecked();
  await expect(
    pageN.getByRole("link", { name: "Application settings" }),
  ).toHaveAttribute("href", "/settings/applications");
  await expect(
    pageN.getByRole("radio", { name: /Review first/ }),
  ).toBeChecked();
  // What a Like does, then the Apply click's review box, unticked by default (2026-11-01).
  await expect(
    pageN.getByText(/A Like on a posting in Discover asks the app/),
  ).toBeVisible();
  const review = pageN
    .getByRole("group", { name: "When you click Apply on a posting" })
    .getByRole("checkbox", {
      name: "Let me review each filled form before it is sent",
    });
  await expect(review).not.toBeChecked();
  await press(pageN.getByRole("radio", { name: "Warm" }), "Space");
  await noDash(pageN);
  await shots(pageN, "step-7");
  await next(pageN);

  await step(pageN, 10);
  const summary = pageN.locator("dl");
  await expect(summary).toContainText("AI engineer, Applied AI engineer");
  await expect(summary).toContainText("Paris; Hybrid");
  await expect(summary).toContainText("Freelance mission, Permanent");
  await expect(summary).toContainText(`Why you are looking: ${WHY}`);
  await expect(summary).toContainText(
    "Notice period: 1 month; earliest start: January 2027",
  );
  await expect(summary).toContainText(
    "Work authorisation: France, you may work there, no visa sponsorship needed",
  );
  await expect(summary).toContainText("Rather not say");
  await expect(summary).toContainText(
    "Review first after a Like; Apply sends each filled form for you",
  );
  // N saved a model key in step 1: the summary asks for none.
  await expect(pageN.getByLabel("API key", { exact: true })).toHaveCount(0);
  // N skipped Websites to search: the summary says the list is empty.
  await expect(summary).toContainText("Nothing yet");
  await expect(
    pageN.getByText(/Your list of websites is empty, so the first search/),
  ).toBeVisible();
  await noDash(pageN);
  await shots(pageN, "summary");
  await press(pageN.getByRole("button", { name: "Start" }), "Enter");
  await expect(pageN.getByText(NO_WEBSITES)).toBeVisible();
  await expect(pageN).toHaveURL(/\/jobs$/);
  const findJobs = pageN.getByRole("dialog", { name: "Find jobs" });
  await expect(findJobs).toBeVisible();
  // It opens on the main search's form (jobs J33); Escape closes Find jobs.
  await pageN.keyboard.press("Escape");
  await expect(findJobs).toBeHidden();
  const sweeps = await pageN.request.get("/api/jobs/sweeps?limit=1");
  expect(((await sweeps.json()) as { items: unknown[] }).items).toEqual([]);

  const profile = (await (await pageN.request.get("/api/profile")).json()) as {
    sections: {
      search: Record<string, unknown>;
      answers: Record<string, unknown>;
      preferences: { documents_tone: string };
    };
    completeness: { sections: Record<string, unknown> };
  };
  expect(profile.sections.search).toMatchObject({
    title_include: { terms: ["AI engineer", "Applied AI engineer"] },
    seniority: ["senior"],
    location: { terms: ["Paris"] },
    remote_stance: "hybrid",
    contract_types: ["Freelance", "CDI"],
    compensation: { salary: null, daily_rate: null },
  });
  expect(profile.sections.answers).toMatchObject({
    motivation: WHY,
    notice_period: "1 month",
    earliest_start: "January 2027",
    work_authorization: [
      { country: "France", answer: "Yes", needs_sponsorship: false },
    ],
    salary_stance: "leave_blank",
  });
  expect(profile.completeness.sections.answers).toEqual({
    percent: 100,
    missing: [],
  });
  expect(profile.sections.preferences.documents_tone).toBe("warm");
  const settings = (await (
    await pageN.request.get("/api/apply/settings")
  ).json()) as {
    mode_after_like: string;
    review_before_send: boolean;
  };
  expect(settings.mode_after_like).toBe("review");
  expect(settings.review_before_send).toBe(false);
  expect((await stateOf(pageN)).completed_at).not.toBeNull();
});

test("signing in again lands on the home page, with no card", async () => {
  await signOut(pageN, N.name);
  await signIn(pageN, N.email, PASSWORD);
  await expect(pageN).toHaveURL(/\/overview$/);
  await expect(pageN.locator("html[data-onboarding]")).toHaveAttribute(
    "data-onboarding",
    "stay",
  );
  await expect(
    pageN.getByRole("region", { name: "Finish setting up" }),
  ).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("person B gets the wizard and cannot leave it before it is done", async () => {
  await accept(pageB, await invite(B.email), B.name);
  await expect(pageB).toHaveURL(/\/welcome$/);
  await expect(pageB.locator("html")).toHaveAttribute(
    "data-onboarding",
    "welcome",
  );
  expect(await stateOf(pageB)).toMatchObject({ completed_at: null });
  await step(pageB, 1);
  await expect(pageB.getByRole("button", { name: "Skip for now" })).toHaveCount(
    0,
  );
  // No link to another page of the app: only Sign out leads out (the Anthropic Console opens
  // in a new tab).
  await expect(pageB.locator('a:not([target="_blank"])')).toHaveCount(0);
  // Any page of the app sends B back, the page asked for kept for the end.
  await pageB.goto("/applications?tab=sent");
  await expect(pageB).toHaveURL(
    /\/welcome\?next=%2Fapplications%3Ftab%3Dsent$/,
  );
  await step(pageB, 1);
  await noDash(pageB);
  await shots(pageB, "held");
  await pageB.getByRole("button", { name: "Sign out" }).click();
  await expect(pageB.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await signIn(pageB, B.email, PASSWORD);
  await expect(pageB).toHaveURL(/\/welcome$/);
  await step(pageB, 1);
  // The summary typed in the address opens Model access while no credential is saved.
  await pageB.goto("/welcome?step=summary");
  await step(pageB, 1);
  await expect(pageB.getByRole("button", { name: "Start" })).toHaveCount(0);
});

test("B, with a credential, roles and no website, ends the wizard without a sweep", async () => {
  const saved = await pageB.request.put("/api/me/model-credential", {
    headers: CSRF,
    data: { kind: "anthropic_api_key", secret: KEY },
  });
  expect(saved.status()).toBe(200);
  await putSection(pageB, "search", (stored) => ({
    ...stored,
    title_include: { terms: ["Analytics engineer"], advanced_regex: false },
    web_search: false, // Jobs J21: nothing at all to search
  }));
  await pageB.goto("/welcome?step=summary");
  await step(pageB, 10);
  await expect(
    pageB.getByText(/Your list of websites is empty, so the first search/),
  ).toBeVisible();
  await noDash(pageB);
  await shots(pageB, "summary");
  await press(pageB.getByRole("button", { name: "Start" }), "Enter");
  await expect(pageB.getByText(NO_WEBSITES)).toBeVisible();
  await expect(pageB).toHaveURL(/\/jobs$/);
  await expect(pageB.locator("html")).toHaveAttribute(
    "data-onboarding",
    "stay",
  );
  expect((await stateOf(pageB)).completed_at).not.toBeNull();
  const sweeps = await pageB.request.get("/api/jobs/sweeps?limit=1");
  expect(((await sweeps.json()) as { items: unknown[] }).items).toEqual([]);
});
