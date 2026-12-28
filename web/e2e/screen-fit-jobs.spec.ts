import path from "node:path";
import { fileURLToPath } from "node:url";

import { expect, test, type Page } from "@playwright/test";

import { belowFooter } from "./screen-fit-helpers";

/**
 * The jobs pages fit the screen (#1039): at 1280 by 720 and 1512 by 778 the white panel of the
 * shell does not scroll, and the page's title stays in view, on the Pages stories with the most
 * in them (long lists, a long posting, a long document). The List is the exception (owner,
 * 2026-12-28, #1056), tested on its own below. E2E_SHOTS=<folder> saves each page at 1512 by 778
 * there.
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
 * a window that fits the screen: at 1280 by 720 and 1512 by 778 the panel does not scroll (the
 * List's by no more than its top, #1056). At 1280 by 640 the Map's may, since the page never
 * shrinks below its floors, but no box of the page runs under the shell's footer, and the actions
 * of both rows stay on screen.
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
      const top = name === "the List" ? (await panes(page)).rest : 0;
      if (!scrolls)
        expect(fit!.overflow, `${name} scrolls the panel`).toBeLessThanOrEqual(
          top + 2,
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

/** The List's panes: where they start in the panel's content (the top's height) and now, and how
 * far above the footer each pane ends, in px. */
async function panes(page: Page) {
  const box = await page.evaluate(() => {
    const panel = document.querySelector("[data-scroll-panel]");
    const footer = document.querySelector("[data-scroll-panel] footer");
    const group = document.querySelector("main [data-tall]");
    if (!panel || !footer || !group) return null;
    const top =
      group.getBoundingClientRect().top - panel.getBoundingClientRect().top;
    const floor = footer.getBoundingClientRect().top;
    return {
      rest: Math.round(top + panel.scrollTop),
      top: Math.round(top),
      overflow: panel.scrollHeight - panel.clientHeight,
      panes: [...group.querySelectorAll("[data-slot=resizable-panel]")].map(
        (pane) => {
          const at = pane.getBoundingClientRect();
          return {
            top: Math.round(at.top - panel.getBoundingClientRect().top),
            toFooter: Math.round(floor - at.bottom),
          };
        },
      ),
    };
  });
  expect(box, "the List's panes are on the page").not.toBeNull();
  return box!;
}

/**
 * The List's top is compact and its panes are tall (owner, 2026-12-28, #1056): at rest the top
 * takes at most 200 px of the panel, with active filters too (their chips share the tabs' row);
 * the panel scrolls by that top and no more; on the long list, scrolled to its end, the list and
 * the posting each fill the panel down to its footer, their headers in view, and a wheel turned
 * down over the list scrolls the panel first, the list staying at its top.
 */
for (const size of [
  { width: 1280, height: 720 },
  { width: 1512, height: 778 },
])
  for (const { name, story, long, status, sheet } of [
    {
      name: "a long list",
      story: "pages-jobs-jobs--browse-postings",
      long: true,
      status: false,
      sheet: false,
    },
    // A status picked here, the way the person does: one chip.
    {
      name: "a status picked",
      story: "pages-jobs-jobs--browse-postings",
      long: false,
      status: true,
      sheet: false,
    },
    // Its story opens the Filters sheet: closed here, the three filters stay as chips.
    {
      name: "three filters",
      story: "pages-jobs-jobs--filter-the-postings",
      long: false,
      status: false,
      sheet: true,
    },
  ])
    test(`the List's panes take the panel's height under a compact top at ${String(size.width)} by ${String(size.height)}, ${name}`, async ({
      page,
    }) => {
      await page.setViewportSize(size);
      await page.goto(`/iframe.html?id=${story}&viewMode=story`);
      await expect(page.getByText(/Open full page/).first()).toBeVisible();
      if (status) {
        await page.getByRole("button", { name: /^Shortlisted: \d/ }).click();
        await expect(
          page.getByRole("list", { name: "Active filters" }),
        ).toBeVisible();
      }
      if (sheet) {
        await expect(
          page.getByRole("dialog", { name: "Filters" }),
        ).toBeVisible();
        await page.keyboard.press("Escape");
        await expect(page.getByRole("dialog")).toHaveCount(0);
      }
      await page.evaluate(() => document.fonts.ready);
      await page.locator("[data-scroll-panel]").evaluate((panel) => {
        panel.scrollTop = 0;
      });
      const rest = await panes(page);
      expect(rest.rest, "the top's height").toBeLessThanOrEqual(200);
      expect(
        rest.overflow,
        "the panel scrolls by the top only",
      ).toBeLessThanOrEqual(rest.rest + 2);
      for (const name of ["Find jobs", "Add a posting"])
        await expect(
          page.getByRole("button", { name, exact: true }),
        ).toBeInViewport();
      await expect(
        page.getByRole("button", { name: /^Filters/ }),
      ).toBeInViewport();
      await expect(page.getByRole("searchbox").first()).toBeInViewport();
      await expect(
        page.getByRole("toolbar", { name: "Postings per status" }),
      ).toBeInViewport();
      if (!long) {
        await expect(
          page.getByRole("list", { name: "Active filters" }),
        ).toBeInViewport();
        await expect(
          page.getByRole("button", { name: "Clear filters" }),
        ).toBeInViewport({ ratio: 1 });
        return;
      }
      if (shots && size.width === 1512)
        await page.screenshot({
          path: path.join(shots, "jobs-list-rest.png"),
        });

      // A wheel over the list scrolls the panel first.
      const list = page.getByRole("list", { name: "Postings" });
      // A point of the list in view: hover() would scroll the panel itself to the list's middle.
      const box = (await list.boundingBox())!;
      await page.mouse.move(box.x + 40, box.y + 40);
      await page.mouse.wheel(0, 120);
      await expect
        .poll(() =>
          page
            .locator("[data-scroll-panel]")
            .evaluate((panel) => panel.scrollTop),
        )
        .toBeGreaterThan(0);
      const scroller = await list.evaluate((element) => {
        let at: Element | null = element;
        while (at && at.scrollHeight <= at.clientHeight) at = at.parentElement;
        return at?.scrollTop ?? -1;
      });
      expect(
        scroller,
        "the list stays at its top while the panel scrolls",
      ).toBe(0);

      await page.locator("[data-scroll-panel]").evaluate((panel) => {
        panel.scrollTop = panel.scrollHeight;
      });
      const end = await panes(page);
      expect(end.panes, "the list and the posting").toHaveLength(2);
      for (const pane of end.panes) {
        expect(
          Math.abs(pane.top),
          "a pane starts at the panel's top",
        ).toBeLessThanOrEqual(2);
        expect(
          pane.toFooter,
          "a pane reaches down to the footer",
        ).toBeLessThanOrEqual(26);
        expect(
          pane.toFooter,
          "a pane ends above the footer",
        ).toBeGreaterThanOrEqual(-2);
      }
      await expect(
        page.getByRole("checkbox", {
          name: "Select every posting in this view",
        }),
      ).toBeInViewport();
      await expect(
        page
          .getByRole("region", { name: "Selected posting" })
          .getByRole("heading", { level: 2 })
          .first(),
      ).toBeInViewport();
      if (shots && size.width === 1512)
        await page.screenshot({
          path: path.join(shots, "jobs-list-scrolled.png"),
        });
    });
