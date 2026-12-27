import { expect, test, type Page } from "@playwright/test";

/**
 * Settings and Admin fit the screen (UI21, #1042): at 1280 by 720 and 1512 by 778 the shell's
 * content area (the white panel, `[data-scroll-panel]`) does not scroll, and every part of a long
 * page is one click away in the list beside it. Each page is a Pages story of Storybook: the real
 * routes and shell, with the fake api and fixtures of the stories (many agents, a long prompt,
 * many accounts and links). Run through screen-fit-all.config.ts, which builds and serves
 * Storybook.
 */
const SCREENS = [
  { width: 1280, height: 720 },
  { width: 1512, height: 778 },
] as const;

/** A story, the heading its page shows, and the parts listed beside it when it has some. */
const PAGES: readonly { story: string; heading: string; parts?: string }[] = [
  {
    story: "pages-settings-search--tell-the-search-what-to-look-for",
    heading: "Settings",
    parts: "Search settings parts",
  },
  {
    story: "pages-settings-applying--send-without-reviewing",
    heading: "Settings",
    parts: "Applying parts",
  },
  {
    story: "pages-settings-account--manage-my-account",
    heading: "Settings",
    parts: "Account parts",
  },
  {
    story: "pages-settings-account--from-an-old-link",
    heading: "Settings",
    parts: "Account parts",
  },
  {
    story: "pages-documents-templates--browse-templates",
    heading: "Templates",
  },
  {
    story: "pages-admin-users--many-accounts-and-links",
    heading: "Settings",
    parts: "Users parts",
  },
  {
    story: "pages-admin-agents--browse-agents-by-category",
    heading: "Settings",
    parts: "Categories",
  },
  {
    story: "pages-admin-agent--edit-a-long-prompt",
    heading: "browser_discovery",
    parts: "Agent parts",
  },
];

/** How far the white panel would scroll: its content's height past its own, in pixels. */
async function overflow(page: Page): Promise<number> {
  return page
    .locator("[data-scroll-panel]")
    .evaluate((panel) => panel.scrollHeight - panel.clientHeight);
}

for (const screen of SCREENS)
  for (const { story, heading, parts } of PAGES)
    test(`${story} fits ${String(screen.width)} by ${String(screen.height)}`, async ({
      page,
    }) => {
      await page.setViewportSize(screen);
      await page.goto(`/iframe.html?id=${story}&viewMode=story`);
      await expect(
        page.getByRole("heading", { level: 1, name: heading }),
      ).toBeVisible();
      await expect(page.getByText(/^Loading/)).toHaveCount(0);
      if (parts) {
        const list = page.getByRole("navigation", { name: parts });
        const names = list.getByRole("button");
        const count = await names.count();
        expect(count).toBeGreaterThan(1);
        // Each part in turn: the page still fits, and the list stays in view.
        for (let i = 0; i < count; i++) {
          await names.nth(i).click();
          await expect(names.nth(i)).toHaveAttribute("aria-current", "true");
          await expect(list).toBeInViewport();
          expect(
            await overflow(page),
            `part ${String(i + 1)}`,
          ).toBeLessThanOrEqual(2);
        }
      }
      expect(await overflow(page)).toBeLessThanOrEqual(2);
      await expect(page.getByRole("heading", { level: 1 })).toBeInViewport();
    });
