import path from "node:path";
import { fileURLToPath } from "node:url";

import { expect, test, type Page } from "@playwright/test";

/**
 * The jobs pages fit the screen (#1039): at 1280 by 720 and 1512 by 778 the white panel of the
 * shell does not scroll, and the page's title stays in view, on the Pages stories with the most
 * in them (long lists, a long posting, a long document). E2E_SHOTS=<folder> saves each page at
 * 1512 by 778 there.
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

/** A story of a page, and a text that is only on screen once its data has loaded. */
const PAGES: { name: string; story: string; ready: RegExp }[] = [
  {
    name: "overview",
    story: "pages-overview-overview--see-what-needs-you",
    ready: /Best matches/,
  },
  {
    name: "overview-busy",
    story: "pages-overview-overview--on-a-busy-day",
    ready: /Best matches/,
  },
  {
    name: "jobs",
    story: "pages-jobs-jobs--select-a-posting",
    ready: /Open full page/,
  },
  {
    name: "jobs-map",
    story: "pages-jobs-map--see-where-the-postings-are",
    ready: /postings? placed/,
  },
  {
    name: "jobs-insights",
    story: "pages-jobs-your-search-in-numbers--see-where-my-search-stands",
    ready: /From found to interview/,
  },
  {
    name: "job",
    story: "pages-jobs-posting--see-everything-about-a-posting",
    ready: /^Posting$/,
  },
  {
    name: "job-long",
    story: "pages-jobs-posting--read-a-long-posting",
    ready: /^Posting$/,
  },
  {
    name: "job-document",
    story: "pages-documents-posting-document--read-the-written-cv",
    ready: /Ask for a change/,
  },
  {
    name: "job-interview",
    story: "pages-documents-interview-preparation--read-the-preparation",
    ready: /Practice/,
  },
  {
    name: "discover",
    story: "pages-discover-discover--like-or-pass-a-posting",
    ready: /Like/,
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

for (const size of SIZES) {
  test.describe(`${size.width} by ${size.height}`, () => {
    test.use({ viewport: size });
    for (const { name, story, ready } of PAGES) {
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
      });
    }
  });
}
