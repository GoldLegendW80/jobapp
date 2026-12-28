import path from "node:path";
import { fileURLToPath } from "node:url";

import { expect, test, type Page } from "@playwright/test";

import { belowFooter } from "./screen-fit-helpers";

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
        for (const column of await columns(page))
          if (column.height >= 0)
            expect(
              column.height,
              `${name}: ${column.name} height`,
            ).toBeGreaterThanOrEqual(256);
      });
    }
  });
}

/**
 * The Map under what real data adds above it (#1052): the reminder to finish setting up, and a
 * search in progress too. The map and the places take the height left, the pin legend at the foot
 * of the places, so nothing scrolls the panel or runs under the shell's footer. The rule starts at
 * 1280 by 640; with a search in progress too, at 1280 by 720 (below, the panel scrolls).
 */
const MAP_CASES: {
  name: string;
  story: string;
  ready: (page: Page) => ReturnType<Page["getByLabel"]>;
  size: { width: number; height: number };
  map: number;
}[] = [
  ...[
    { size: { width: 1280, height: 640 }, map: 100 },
    { size: { width: 1280, height: 720 }, map: 100 },
    { size: { width: 1512, height: 778 }, map: 225 },
  ].map((one) => ({
    ...one,
    name: "the setup reminder",
    story: "pages-jobs-map--see-the-map-under-the-setup-reminder",
    ready: (page: Page) =>
      page.getByRole("heading", { name: "Finish setting up" }),
  })),
  ...[
    { width: 1280, height: 720 },
    { width: 1512, height: 778 },
  ].map((size) => ({
    name: "the setup reminder and a search in progress",
    story: "pages-jobs-map--see-the-map-while-a-search-runs",
    ready: (page: Page) => page.getByLabel("Search in progress"),
    size,
    map: 100,
  })),
];

for (const { name, story, ready, size, map } of MAP_CASES) {
  test(`the map fits under ${name} at ${String(size.width)} by ${String(size.height)}`, async ({
    page,
  }) => {
    await page.setViewportSize(size);
    await page.goto(`/iframe.html?id=${story}&viewMode=story`);
    await expect(ready(page)).toBeVisible();
    await expect(page.getByText(/postings? placed/).first()).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    const fit = await measure(page);
    expect(fit, "the shell's white panel is on the page").not.toBeNull();
    expect(fit!.overflow, "the map scrolls the panel").toBeLessThanOrEqual(2);
    const boxes = await page.evaluate(() => {
      const box = (selector: string) =>
        document.querySelector(selector)?.getBoundingClientRect();
      const group = document.querySelector(
        '[role="group"][aria-label="World map"]',
      );
      return {
        footer: box("[data-scroll-panel] footer")?.top ?? -1,
        legend: box('ul[aria-label^="Pin colours"]')?.bottom ?? -1,
        grid: group?.closest("section")?.getBoundingClientRect().bottom ?? -1,
        map: group?.getBoundingClientRect().height ?? -1,
      };
    });
    expect(boxes.footer, "the shell's footer is on the page").toBeGreaterThan(
      0,
    );
    expect(boxes.legend, "the pin legend is on the page").toBeGreaterThan(0);
    expect(
      boxes.legend,
      "the pin legend ends above the footer",
    ).toBeLessThanOrEqual(boxes.footer + 2);
    expect(boxes.grid, "the map ends above the footer").toBeLessThanOrEqual(
      boxes.footer + 2,
    );
    expect(boxes.map, "the map's height").toBeGreaterThanOrEqual(map);
  });
}

/**
 * The List and the Map under the setup reminder and a search in progress (#1054), one row each on
 * a window that fits the screen: at 1280 by 720 and 1512 by 778 the panel does not scroll. At 1280
 * by 640 it may, since the page never shrinks below its floors, but no box of the page runs under
 * the shell's footer, and the actions of both rows stay on screen.
 */
const UNDER_BOTH: { name: string; story: string; ready: RegExp }[] = [
  {
    name: "the List",
    story: "pages-jobs-jobs--see-the-list-while-a-search-runs",
    ready: /Atelier Brume/,
  },
  {
    name: "the Map",
    story: "pages-jobs-map--see-the-map-while-a-search-runs",
    ready: /postings? placed/,
  },
];

for (const { size, scrolls } of [
  { size: { width: 1280, height: 640 }, scrolls: true },
  { size: { width: 1280, height: 720 }, scrolls: false },
  { size: { width: 1512, height: 778 }, scrolls: false },
])
  for (const { name, story, ready } of UNDER_BOTH)
    test(`${name} fits under the setup reminder and a search in progress at ${String(size.width)} by ${String(size.height)}`, async ({
      page,
    }) => {
      await page.setViewportSize(size);
      await page.goto(`/iframe.html?id=${story}&viewMode=story`);
      await expect(page.getByLabel("Search in progress")).toBeVisible();
      await expect(page.getByText(ready).first()).toBeVisible();
      await page.evaluate(() => document.fonts.ready);
      await expect(
        page.getByRole("link", { name: "Continue setup" }),
      ).toBeInViewport();
      await expect(
        page.getByRole("button", { name: "Watch the browser" }),
      ).toBeInViewport();
      const fit = await measure(page);
      expect(fit, "the shell's white panel is on the page").not.toBeNull();
      if (!scrolls)
        expect(fit!.overflow, `${name} scrolls the panel`).toBeLessThanOrEqual(
          2,
        );
      const under = await belowFooter(page);
      expect(under, "the shell's footer is on the page").not.toBeNull();
      expect(under!, `${name} runs under the footer`).toBeLessThanOrEqual(2);
    });

/** Below the measured sizes the panel may scroll, but no column is squeezed out of sight. */
const SHORT_SIZES = [
  { width: 844, height: 390 },
  { width: 1280, height: 560 },
] as const;

/** The stories whose columns are measured on a short screen, and what must stay reachable. */
const SHORT_PAGES: {
  name: string;
  story: string;
  target: (page: Page) => ReturnType<Page["getByRole"]>;
}[] = [
  {
    name: "job-long",
    story: "pages-jobs-posting--read-a-long-posting",
    target: (page) => page.getByRole("button", { name: "Apply", exact: true }),
  },
  {
    name: "jobs-insights",
    story: "pages-jobs-your-search-in-numbers--see-where-my-search-stands",
    target: (page) =>
      page.getByRole("heading", { name: "From found to interview" }),
  },
];

/** The visible height of the body's box and of the main column. */
async function columns(page: Page) {
  return page.evaluate(() =>
    ["Page body", "Main column"].map((name) => {
      const column = document.querySelector<HTMLElement>(
        `main [role="region"][aria-label="${name}"]`,
      );
      return { name, height: column?.clientHeight ?? -1 };
    }),
  );
}

for (const size of SHORT_SIZES) {
  test.describe(`${size.width} by ${size.height}`, () => {
    test.use({ viewport: size });
    for (const { name, story, target } of SHORT_PAGES) {
      test(`${name} keeps its columns 16rem high and its action reachable`, async ({
        page,
      }) => {
        await page.goto(`/iframe.html?id=${story}&viewMode=story`);
        const wanted = target(page);
        await expect(wanted).toBeAttached();
        for (const column of await columns(page))
          expect(column.height, `${column.name} height`).toBeGreaterThanOrEqual(
            256,
          );
        await wanted.scrollIntoViewIfNeeded();
        await expect(wanted).toBeInViewport();
        const onTop = await wanted.evaluate((element) => {
          const box = element.getBoundingClientRect();
          const hit = document.elementFromPoint(
            box.left + box.width / 2,
            box.top + box.height / 2,
          );
          return hit !== null && element.contains(hit);
        });
        expect(onTop, `${name}: the action is the element at its point`).toBe(
          true,
        );
      });
    }
  });
}
