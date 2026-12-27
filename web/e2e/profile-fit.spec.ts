import { expect, test, type BrowserContext, type Page } from "@playwright/test";

import {
  caddyUrl,
  clearAttempts,
  cliImportProfile,
  cliLink,
  newContext,
  setPassword,
} from "./stack";

/**
 * The profile pages fit the screen (owner, 2026-12-26, issue #1040): at 1280 by 720 and 1512 by
 * 778 the shell's panel never scrolls, with a long profile (14 jobs, 5 schools, 12 fact parts,
 * long answers); the long part of each page scrolls inside its own panel, under its heading.
 * Runs in the identity group (identity-all.config.ts) against the real stack through Caddy.
 */
test.describe.configure({ mode: "serial" });
test.skip(!caddyUrl, "set E2E_CADDY_URL with the Compose stack running");

const run = Date.now().toString(36);
const EMAIL = `e2e-profile-fit-${run}@example.org`;
const NAME = "Sasha Example";
const PASSWORD = `profile fit ${run} passphrase`;
const CSRF = { "X-Requested-With": "jobapp" };
const SIZES = [
  { width: 1280, height: 720 },
  { width: 1512, height: 778 },
];
const LONG =
  "Led a team of four on a data platform for invented customers, from the first prototype to a service used every day, with its tests, its runbooks and its on call rota.";

const terms = (list: string[]) => ({ advanced_regex: false, terms: list });

/** A long, made up profile in the export format (api/app/profile/schemas.py). */
function longProfile() {
  const employers = Array.from({ length: 14 }, (_, i) => ({
    key: `org-${i + 1}`,
    organisation: `Example Company ${i + 1}`,
    title: "Data engineer",
    start: `${2024 - i}-01`,
    end: i === 0 ? null : `${2024 - i}-12`,
    location: "Lyon",
    contract: "CDI",
  }));
  const education = Array.from({ length: 5 }, (_, i) => ({
    school: `Example School ${i + 1}`,
    degree: "MSc Data Science",
    start: `${2005 + i}-09`,
    end: `${2006 + i}-06`,
    location: "Lyon",
    details: LONG,
  }));
  const blocks = Array.from({ length: 12 }, (_, i) => ({
    title: `PROJECT ${i + 1}`,
    body: Array.from({ length: 6 }, () => `- ${LONG}`).join("\n"),
  }));
  return {
    format: "jobapp-profile",
    version: 1,
    exported_at: "2026-12-26T08:00:00Z",
    sections: {
      identity: {
        full_name: NAME,
        headline: "Senior data engineer",
        email: EMAIL,
        phone: "+33 6 00 00 00 00",
        city: "Lyon",
        country: "France",
        linkedin_url: "https://www.linkedin.com/in/sasha-example/",
        website: "https://sasha.example.org/",
        links: Array.from({ length: 6 }, (_, i) => ({
          label: `link ${i + 1}`,
          url: `https://sasha.example.org/${i + 1}`,
        })),
        languages: [
          { name: "French", level: "Native" },
          { name: "English", level: "C1" },
          { name: "Spanish", level: "B2" },
        ],
      },
      experience: { employers, education },
      facts: { blocks },
      skills: {
        years_experience: 15,
        have: Array.from({ length: 10 }, (_, i) => ({
          name: `skill_${i + 1}`,
          ...terms([`tool ${i + 1}`, `framework ${i + 1}`]),
        })),
        adjacent: [],
        none: [],
        gates: [],
      },
      search: {
        title_include: terms(["data engineer"]),
        title_exclude: terms([]),
        location: terms(["Lyon", "Remote"]),
        contract_types: ["CDI"],
        remote_stance: "hybrid",
        min_fit: 70,
        days: 30,
        never_apply: [],
      },
      answers: {
        work_authorization: [
          {
            country: "France",
            answer: LONG,
            needs_sponsorship: false,
          },
        ],
        notice_period: LONG,
        earliest_start: "March 2027",
        salary_policy: LONG,
        relocation: LONG,
        travel: LONG,
        motivation: `${LONG} ${LONG} ${LONG}`,
        heard_about: "The careers page.",
        leave_blank: [],
      },
    },
  };
}

let context: BrowserContext;
let page: Page;
let cvId = "";

test.beforeAll(async ({ browser }) => {
  context = await newContext(browser);
  page = await context.newPage();
});

test.afterAll(async () => {
  await context.close();
  clearAttempts([EMAIL]);
});

/** The shell's panel scrolls by at most 2 px: the page fits the screen. */
async function expectFits(where: string) {
  const panel = page.locator("[data-scroll-panel]");
  await expect(panel).toHaveCount(1);
  await expect
    .poll(
      () =>
        panel.evaluate(
          (element) => element.scrollHeight - element.clientHeight,
        ),
      { message: `${where} scrolls the panel` },
    )
    .toBeLessThanOrEqual(2);
}

/** The long part of the page scrolls inside its own panel, which is itself in view. */
async function expectScrollsInside(where: string) {
  const panels = page.locator("[data-fit-scroll] > div");
  await expect(panels.first(), where).toBeInViewport();
  // A part may hold another (About you: the section, then its parts): one of them scrolls.
  await expect
    .poll(
      () =>
        panels.evaluateAll((all) =>
          all.some((element) => element.scrollHeight > element.clientHeight),
        ),
      { message: `${where}: its long part scrolls inside` },
    )
    .toBe(true);
}

test("a long profile gets its account, its profile and a CV", async () => {
  await page.goto(cliLink(EMAIL));
  await setPassword(page, PASSWORD, NAME);
  expect(cliImportProfile(EMAIL, longProfile())).toMatch(/revision/i);
  const built = await page.request.post("/api/documents/base-cvs", {
    headers: CSRF,
    data: { from: "profile" },
  });
  expect(built.status(), await built.text()).toBe(202);
  cvId = ((await built.json()) as { base_cv: { id: string } }).base_cv.id;
});

for (const size of SIZES) {
  test(`every profile page fits ${size.width} by ${size.height}`, async () => {
    await page.setViewportSize(size);
    const tabs = [
      ["/profile", "Your CVs", false],
      ["/profile/experience", "Experience and education", true],
      ["/profile/about", "About you", true],
      ["/profile/contact", "Contact and links", true],
      ["/profile/matching", "About you", true],
      ["/profile/cv", "Your CVs", false],
    ] as const;
    for (const [path, heading, long] of tabs) {
      await page.goto(path);
      await expect(
        page.getByRole("heading", { level: 2, name: heading }),
      ).toBeVisible();
      await expectFits(path);
      await expect(
        page.getByRole("tablist", { name: "Parts of your profile" }),
      ).toBeInViewport();
      if (long) await expectScrollsInside(path);
    }
    await page.goto("/profile/about");
    await expect(
      page.getByRole("button", { name: "Add a part" }),
    ).toBeInViewport();

    await page.goto(`/profile/cv/${cvId}`);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByTestId("document-view")).toBeVisible();
    await expectFits("a CV");
    await expect(page.getByRole("button", { name: "Rename" })).toBeInViewport();

    for (const step of ["prompt", "documents", "review"]) {
      await page.goto(`/profile/fill?step=${step}`);
      await expect(page.locator(`[data-step="${step}"]`)).toBeVisible();
      await expectFits(`the ${step} step of Fill my profile`);
      await expect(
        page.getByRole("navigation", { name: "Steps" }),
      ).toBeInViewport();
    }
    await page.goto("/profile/fill?step=prompt");
    await expectScrollsInside("the prompt step");
  });
}
