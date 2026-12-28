import path from "node:path";

import { expect, test, type Locator, type Page } from "@playwright/test";

/**
 * Activity, a run, Applications and a site profile fit the screen (issue #1041): at a laptop's
 * sizes the shell's content area never scrolls with long lists, each long list scrolls in its own
 * panel, and the page's header, tabs and actions stay in view at the bottom of that panel. The
 * pages are their Storybook stories, with the fake api's long fixtures (screen-fit-all.config.ts, which builds and serves Storybook).
 */
// E2E_FIT_SHOTS=<folder> keeps a screenshot of each page as the test leaves it.
test.afterEach(async ({ page }, info) => {
  const folder = process.env.E2E_FIT_SHOTS;
  if (!folder) return;
  const name = info.title.replace(/[^a-z0-9]+/gi, "-").toLowerCase();
  await page.screenshot({ path: path.join(folder, `${name}.png`) });
});

const SIZES = [
  { width: 1280, height: 720 },
  { width: 1512, height: 778 },
] as const;

/** One page story, in the frame Storybook renders alone, with no tool bar around it. */
async function openStory(page: Page, id: string) {
  await page.goto(`/iframe.html?id=${id}&viewMode=story`);
}

/** The shell's content area scrolls by at most 2 px: the page fits. Applications' tall tabs
 * (owner, 2026-12-28, #1056) allow the height of the top above them. */
async function expectFits(page: Page) {
  const area = page.locator("[data-scroll-panel]");
  const { scroll, client, top } = await area.evaluate((element) => {
    const tall = element.querySelector("[data-tall]");
    return {
      scroll: element.scrollHeight,
      client: element.clientHeight,
      top: tall
        ? tall.getBoundingClientRect().top -
          element.getBoundingClientRect().top +
          element.scrollTop
        : 0,
    };
  });
  expect(client).toBeGreaterThan(0);
  expect(
    scroll,
    `content area ${String(scroll)} for ${String(client)}`,
  ).toBeLessThanOrEqual(client + top + 2);
}

/** `panel` holds more than it shows, scrolls itself to its end, and the page still fits. */
async function scrollsOnItsOwn(page: Page, panel: Locator) {
  const room = await panel.evaluate((element) => ({
    scroll: element.scrollHeight,
    client: element.clientHeight,
  }));
  expect(room.scroll, "the fixture is longer than its panel").toBeGreaterThan(
    room.client + 50,
  );
  await panel.evaluate((element) => {
    element.scrollTop = element.scrollHeight;
  });
  await expect
    .poll(() => panel.evaluate((element) => element.scrollTop))
    .toBeGreaterThan(0);
  await expectFits(page);
}

for (const size of SIZES) {
  const at = `${String(size.width)} by ${String(size.height)}`;

  test.describe(at, () => {
    test.use({ viewport: size });

    test(`Activity's many runs scroll beside the workflows, at ${at}`, async ({
      page,
    }) => {
      await openStory(page, "pages-activity--many-runs");
      await expect(
        page.getByRole("list", { name: "Ended runs" }),
      ).toBeVisible();
      await expectFits(page);
      await scrollsOnItsOwn(page, mainColumn(page));
      await expect(
        page.getByRole("heading", { level: 1, name: "Activity" }),
      ).toBeInViewport();
      await expect(
        page
          .getByRole("navigation", { name: "Workflows" })
          .getByRole("link", { name: "All workflows" }),
      ).toBeInViewport();
      await expect(
        page.getByText(/On a Claude subscription the amount of a run/),
      ).toBeInViewport();
      // The heading of the group shown stays at the top of the panel.
      await expect(
        page.getByRole("heading", { level: 2, name: /^Ended/ }),
      ).toBeInViewport();
    });

    test(`one workflow's many runs fit, at ${at}`, async ({ page }) => {
      await openStory(page, "pages-activity--many-runs-of-one-workflow");
      await expect(
        page.getByRole("list", { name: "Ended runs" }),
      ).toBeVisible();
      await expectFits(page);
      await scrollsOnItsOwn(page, mainColumn(page));
    });

    test(`a long run's steps and log scroll on their own, at ${at}`, async ({
      page,
    }) => {
      await openStory(page, "pages-activity--a-long-run");
      const filter = page.getByRole("searchbox", { name: "Filter the log" });
      await expect(filter).toBeVisible();
      await expect(
        page.getByRole("list", { name: "Steps" }).getByText("Page 40 read", {
          exact: false,
        }),
      ).toHaveCount(1);
      await expectFits(page);
      await scrollsOnItsOwn(page, page.locator("[data-slot=fit-panel] > div"));
      await expect(
        page
          .getByRole("list", { name: "Steps of this run" })
          .getByRole("listitem")
          .last(),
      ).toBeInViewport();
      await scrollsOnItsOwn(
        page,
        page.getByTestId("run-panel").locator(":scope > div").last(),
      );
      await expect(filter).toBeInViewport();
      await expect(
        page.getByRole("tab", { name: "Workflow graph" }),
      ).toBeInViewport();
      await expect(
        page.getByRole("heading", { level: 1, name: /Data engineer/ }),
      ).toBeInViewport();
    });

    test(`a long run's graph is one tab away and fits, at ${at}`, async ({
      page,
    }) => {
      await openStory(page, "pages-activity--a-long-runs-graph");
      await expect(
        page.getByRole("tab", { name: "Workflow graph" }),
      ).toHaveAttribute("aria-selected", "true");
      await expect(filterHidden(page)).toBeHidden();
      await expectFits(page);
    });

    test(`many applications: each group a tab, its actions in view, at ${at}`, async ({
      page,
    }) => {
      await openStory(
        page,
        "pages-applications-applications--many-applications",
      );
      const waiting = page.getByRole("region", {
        name: "Waiting for you (14)",
      });
      await expect(waiting).toBeVisible();
      await expectFits(page);
      await scrollsOnItsOwn(page, page.getByRole("tabpanel"));
      await expect(
        page.getByRole("button", { name: /^Approve all ready/ }),
      ).toBeInViewport();
      await expect(
        page.getByRole("link", { name: "Application settings" }),
      ).toBeInViewport();

      await page.getByRole("tab", { name: "Under way" }).click();
      await expect(
        page.getByRole("region", { name: "Under way (18)" }),
      ).toBeVisible();
      await expect(waiting).toBeHidden();
      await scrollsOnItsOwn(page, page.getByRole("tabpanel"));
      await expect(page.getByRole("tab", { name: "Ended" })).toBeInViewport();
    });

    test(`Applications: a compact top, then the tabs and the cards at the panel's height, at ${at}`, async ({
      page,
    }) => {
      await openStory(
        page,
        "pages-applications-applications--many-applications",
      );
      await expect(
        page.getByRole("region", { name: "Waiting for you (14)" }),
      ).toBeVisible();
      const panel = page.locator("[data-scroll-panel]");
      const measure = () =>
        panel.evaluate((element) => {
          const box = element.getBoundingClientRect();
          const tabs = element.querySelector("[data-tall]")!;
          const tabpanel = element.querySelector(
            "[role=tabpanel][data-state=active]",
          )!;
          const footer = element.querySelector("footer")!;
          return {
            overflow: element.scrollHeight - element.clientHeight,
            tabs: Math.round(tabs.getBoundingClientRect().top - box.top),
            tabpanel: Math.round(
              tabpanel.getBoundingClientRect().top - box.top,
            ),
            toFooter: Math.round(
              footer.getBoundingClientRect().top -
                tabpanel.getBoundingClientRect().bottom,
            ),
          };
        });
      const rest = await measure();
      expect(rest.tabpanel, "the top above the cards").toBeLessThanOrEqual(200);
      expect(
        rest.overflow,
        "the panel scrolls by the top only",
      ).toBeLessThanOrEqual(rest.tabs + 2);
      for (const name of ["Waiting for you", "Under way", "Ended"])
        await expect(
          page.locator("[data-slot=key-figure]").filter({ hasText: name }),
        ).toBeInViewport();
      await expect(
        page.getByRole("link", { name: "Application settings" }),
      ).toBeInViewport();

      // A wheel over the cards scrolls the panel first.
      // A point of the cards in view: hover() would scroll the panel itself to their middle.
      const box = (await page.getByRole("tabpanel").boundingBox())!;
      await page.mouse.move(box.x + 40, box.y + 40);
      await page.mouse.wheel(0, 120);
      await expect
        .poll(() => panel.evaluate((element) => element.scrollTop))
        .toBeGreaterThan(0);
      expect(
        await page
          .getByRole("tabpanel")
          .evaluate((element) => element.scrollTop),
        "the cards stay at their top while the panel scrolls",
      ).toBe(0);

      await panel.evaluate((element) => {
        element.scrollTop = element.scrollHeight;
      });
      const end = await measure();
      expect(
        Math.abs(end.tabs),
        "the tabs at the panel's top",
      ).toBeLessThanOrEqual(2);
      expect(
        end.toFooter,
        "the cards reach down to the footer",
      ).toBeLessThanOrEqual(26);
      expect(end.toFooter).toBeGreaterThanOrEqual(-2);
      await expect(
        page.getByRole("tab", { name: /Waiting for you/ }),
      ).toBeInViewport();
      await expect(
        page.getByRole("button", { name: /^Approve all ready/ }),
      ).toBeInViewport();
    });

    test(`Applications in Full auto: the top stays compact, at ${at}`, async ({
      page,
    }) => {
      await openStory(
        page,
        "pages-applications-applications--cancel-during-the-full-auto-hold",
      );
      const today = page.getByRole("region", { name: "Full auto today" });
      await expect(today).toBeVisible();
      const panel = page.locator("[data-scroll-panel]");
      const rest = await panel.evaluate((element) => {
        const tabpanel = element.querySelector(
          "[role=tabpanel][data-state=active]",
        )!;
        const tabs = element.querySelector("[data-tall]")!;
        const top = element.getBoundingClientRect().top;
        return {
          overflow: element.scrollHeight - element.clientHeight,
          tabs: tabs.getBoundingClientRect().top - top,
          tabpanel: tabpanel.getBoundingClientRect().top - top,
        };
      });
      expect(rest.tabpanel, "the top above the cards").toBeLessThanOrEqual(200);
      expect(
        rest.overflow,
        "the panel scrolls by the top only",
      ).toBeLessThanOrEqual(rest.tabs + 2);
      await expect(
        today.getByRole("button", { name: "Details" }),
      ).toBeInViewport();
    });

    test(`Approve all's results scroll with the cards it left out, at ${at}`, async ({
      page,
    }) => {
      await openStory(
        page,
        "pages-applications-applications--many-applications-approved-all",
      );
      const results = page.getByRole("list", { name: "Approve all ready" });
      await expect(results.getByRole("listitem")).toHaveCount(14);
      await expect(
        page.getByRole("region", { name: "Waiting for you (7)" }),
      ).toBeVisible();
      await expectFits(page);
      // The first card left out can be brought into the panel, uncovered by the heading row.
      const card = page.getByRole("tabpanel").getByRole("article").first();
      await card.evaluate((element) => {
        element.scrollIntoView({ block: "center" });
      });
      const hit = await card.evaluate((element) => {
        const box = element.getBoundingClientRect();
        const top = document.elementFromPoint(
          box.left + box.width / 2,
          box.top + box.height / 2,
        );
        return top !== null && element.contains(top);
      });
      expect(hit, "the card's middle is not covered").toBe(true);
      await expect(
        page.getByRole("button", { name: /^Approve all ready/ }),
      ).toBeInViewport();
    });

    test(`a run's long reason scrolls in its card, at ${at}`, async ({
      page,
    }) => {
      await openStory(page, "pages-activity--a-long-runs-long-reason");
      const reason = page.getByTestId("run-reason");
      await expect(reason).toBeVisible();
      await expectFits(page);
      await scrollsOnItsOwn(page, reason);
      await expect(
        page.getByRole("searchbox", { name: "Filter the log" }),
      ).toBeInViewport();
      await expect(
        page.getByRole("tab", { name: "Workflow graph" }),
      ).toBeInViewport();
    });

    test(`what stands above the panels scrolls in the fit area, never the shell, at ${at}`, async ({
      page,
    }) => {
      await openStory(page, "pages-activity--a-long-run");
      const area = page.locator("[data-slot=fit-area]");
      await expect(area).toBeVisible();
      // Banners taller than the window, before the panels.
      await area.evaluate((element) => {
        const banner = document.createElement("div");
        banner.style.height = "2000px";
        banner.style.flexShrink = "0";
        element.prepend(banner);
      });
      await expectFits(page);
      await scrollsOnItsOwn(page, area);
    });

    test(`many ended applications fit, at ${at}`, async ({ page }) => {
      await openStory(
        page,
        "pages-applications-applications--many-applications-ended",
      );
      await expect(
        page.getByRole("region", { name: "Ended (40)" }),
      ).toBeVisible();
      await expectFits(page);
    });

    test(`a site with many sections scrolls them under their actions, at ${at}`, async ({
      page,
    }) => {
      await openStory(
        page,
        "pages-applications-site-profile-run--many-sections",
      );
      await expect(
        page.getByRole("heading", { level: 2, name: "Documents" }),
      ).toBeAttached();
      await expectFits(page);
      await scrollsOnItsOwn(page, mainColumn(page));
      await expect(
        page.getByRole("button", {
          name: "Stop completing my profile on this site",
        }),
      ).toBeInViewport();
      // The last section's heading row, with its Approve, sits at the top of the panel.
      await expect(
        page.getByRole("button", { name: "Approve section" }).last(),
      ).toBeInViewport();
      await expect(
        page.getByRole("heading", { level: 2, name: "Progress" }),
      ).toBeInViewport();
    });
  });
}

const filterHidden = (page: Page) =>
  page.getByRole("searchbox", { name: "Filter the log", includeHidden: true });

/** The main column of a page whose body has a side rail (PageBody fill). */
const mainColumn = (page: Page) =>
  page.getByRole("region", { name: "Main column" });
