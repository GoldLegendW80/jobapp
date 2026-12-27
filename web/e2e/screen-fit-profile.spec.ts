import path from "node:path";
import { fileURLToPath } from "node:url";

import { expect, test, type Page } from "@playwright/test";

/**
 * The profile pages fit the screen (#1040): at 1280 by 720 and 1512 by 778 the white panel of the
 * shell does not scroll, and the page's title stays in view, on the Pages stories of Profile, a
 * CV and Fill my profile, a long career and a long About you among them. Where a page has tabs or
 * steps they stay in view, and on the long ones the open part scrolls inside its own panel.
 * E2E_SHOTS=<folder> saves each page at 1512 by 778 there.
 */
const SIZES = [
  { width: 1280, height: 720 },
  { width: 1512, height: 778 },
] as const;

const shots = process.env.E2E_SHOTS
  ? path.resolve(
      path.dirname(fileURLToPath(import.meta.url)),
      "..",
      process.env.E2E_SHOTS,
    )
  : null;

/**
 * A story of a page; a text only on screen once its data has loaded; the tab list or the steps
 * that must stay in view; whether its open part is long enough to scroll inside.
 */
const PAGES: {
  name: string;
  story: string;
  ready: RegExp;
  nav?: "tablist" | "navigation";
  long?: boolean;
}[] = [
  {
    name: "profile",
    story: "pages-profile-profile--see-my-whole-profile",
    ready: /Upload your CV/,
    nav: "tablist",
  },
  {
    name: "profile-empty",
    story: "pages-profile-profile--start-from-an-empty-profile",
    ready: /What your profile still needs/,
    nav: "tablist",
  },
  {
    name: "profile-experience",
    story: "pages-profile-profile--list-my-jobs-and-schools",
    ready: /Add employer/,
    nav: "tablist",
    long: true,
  },
  {
    name: "profile-experience-long",
    story: "pages-profile-profile--keep-a-long-career-on-one-screen",
    ready: /Add employer/,
    nav: "tablist",
    long: true,
  },
  {
    name: "profile-about",
    story: "pages-profile-profile--edit-my-skills",
    ready: /Fact base size/,
    nav: "tablist",
    long: true,
  },
  {
    name: "profile-about-long",
    story: "pages-profile-profile--read-a-long-about-you",
    ready: /Project 12/,
    nav: "tablist",
    long: true,
  },
  {
    name: "profile-about-without-key",
    story:
      "pages-profile-profile--edit-my-skills-and-answers-without-a-model-key",
    ready: /Fact base size/,
    nav: "tablist",
    long: true,
  },
  {
    name: "profile-contact",
    story: "pages-profile-profile--keep-my-contact-details",
    ready: /Contact and links/,
    nav: "tablist",
    long: true,
  },
  {
    name: "profile-matching",
    story: "pages-profile-profile--open-an-old-link-to-my-skills",
    ready: /Fact base size/,
    nav: "tablist",
  },
  {
    name: "cv",
    story: "pages-profile-cv--open-one-cv",
    ready: /Ask for a change/,
  },
  {
    name: "fill-prompt",
    story:
      "pages-profile-fill-my-profile--analyze-my-computer-with-a-coding-assistant",
    ready: /Copy the prompt/,
    nav: "navigation",
    long: true,
  },
  {
    name: "fill-documents",
    story: "pages-profile-fill-my-profile--add-my-documents",
    ready: /Add your documents/,
    nav: "navigation",
  },
  {
    name: "fill-review",
    story: "pages-profile-fill-my-profile--review-what-the-agent-proposes",
    ready: /Review what the agent proposes/,
    nav: "navigation",
    long: true,
  },
];

/** How far the white panel can scroll, and whether the page's title is inside it. */
async function measure(page: Page) {
  return page.evaluate(() => {
    const panel = document.querySelector<HTMLElement>("[data-scroll-panel]");
    const title = document.querySelector("main h1");
    if (!panel || !title) return null;
    const box = panel.getBoundingClientRect();
    const head = title.getBoundingClientRect();
    return {
      overflow: panel.scrollHeight - panel.clientHeight,
      titleInView: head.top >= box.top && head.bottom <= box.bottom,
    };
  });
}

/** Whether one of the page's own scrolling parts (FitPanel) holds more than it shows. */
async function scrollsInside(page: Page) {
  return page
    .locator("[data-slot=fit-panel][data-fits] > div")
    .evaluateAll((all) =>
      all.some((element) => element.scrollHeight > element.clientHeight + 2),
    );
}

for (const size of SIZES) {
  test.describe(`${size.width} by ${size.height}`, () => {
    test.use({ viewport: size });
    for (const { name, story, ready, nav, long } of PAGES) {
      test(`${name} fits the screen`, async ({ page }) => {
        await page.goto(`/iframe.html?id=${story}&viewMode=story`);
        await expect(page.getByText(ready).first()).toBeVisible();
        await expect(page.locator("main h1").first()).toBeVisible();
        await page.evaluate(() => document.fonts.ready);
        const fit = await measure(page);
        if (shots && size.width === 1512)
          await page.screenshot({ path: path.join(shots, `${name}.png`) });
        expect(fit, "the shell's white panel is on the page").not.toBeNull();
        expect(fit!.overflow, `${name} scrolls the panel`).toBeLessThanOrEqual(
          2,
        );
        expect(fit!.titleInView).toBe(true);
        if (nav === "tablist")
          await expect(
            page.getByRole("tablist", { name: "Parts of your profile" }),
          ).toBeInViewport({ ratio: 1 });
        if (nav === "navigation")
          await expect(
            page.getByRole("navigation", { name: "Steps" }),
          ).toBeInViewport({ ratio: 1 });
        if (long)
          expect(
            await scrollsInside(page),
            `${name}: its long part scrolls inside its own panel`,
          ).toBe(true);
      });
    }
  });
}

test.describe("1280 by 720, the long About you", () => {
  test.use({ viewport: { width: 1280, height: 720 } });
  test("keeps Add a part in view under its scrolling parts", async ({
    page,
  }) => {
    await page.goto(
      "/iframe.html?id=pages-profile-profile--read-a-long-about-you&viewMode=story",
    );
    await expect(page.getByText(/Project 12/).first()).toBeAttached();
    await expect(
      page.getByRole("button", { name: "Add a part" }),
    ).toBeInViewport({ ratio: 1 });
  });

  test("opens a new part in view, its heading field focused", async ({
    page,
  }) => {
    await page.goto(
      "/iframe.html?id=pages-profile-profile--read-a-long-about-you&viewMode=story",
    );
    await expect(page.getByText(/Project 12/).first()).toBeAttached();
    await page.getByRole("button", { name: "Add a part" }).click();
    const heading = page.locator('input[id$="-heading"]').last();
    await expect(heading).toBeFocused();
    await expect(heading).toBeInViewport({ ratio: 1 });
  });

  test("names its scrolling parts", async ({ page }) => {
    await page.goto(
      "/iframe.html?id=pages-profile-profile--read-a-long-about-you&viewMode=story",
    );
    const parts = page.getByRole("region", { name: "The parts of About you" });
    await expect(parts).toHaveAttribute("tabindex", "0");
    // One scroller on this tab: the section around the parts does not scroll too.
    await expect(page.locator("[data-slot=fit-panel][data-fits]")).toHaveCount(
      1,
    );
  });
});

test.describe("1512 by 778, a draft and the width", () => {
  test.use({ viewport: { width: 1512, height: 778 } });
  test("keeps an unsaved field mounted across 1280 by 640", async ({
    page,
  }) => {
    await page.goto(
      "/iframe.html?id=pages-profile-profile--list-my-jobs-and-schools&viewMode=story",
    );
    await expect(page.getByText(/Add employer/).first()).toBeVisible();
    const field = page.getByRole("tabpanel").getByRole("textbox").first();
    // A remount would give a new element without the mark, at its saved value.
    await field.evaluate((element) => {
      element.setAttribute("data-draft", "");
    });
    await field.fill("Example Draft Company");
    for (const { fits, ...size } of [
      { width: 1100, height: 778, fits: false },
      { width: 1512, height: 778, fits: true },
      { width: 1512, height: 600, fits: false },
      { width: 1512, height: 778, fits: true },
    ]) {
      await page.setViewportSize(size);
      // The layout has switched before the draft is looked at.
      await expect(
        page.locator("[data-slot=fit-panel][data-fits]"),
      ).toHaveCount(fits ? 1 : 0);
      const draft = page.locator("[data-draft]");
      await expect(draft, `${size.width} by ${size.height}`).toHaveCount(1);
      await expect(draft).toHaveValue("Example Draft Company");
    }
  });
});
