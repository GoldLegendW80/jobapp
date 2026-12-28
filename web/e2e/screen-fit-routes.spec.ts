import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { expect, test, type Page } from "@playwright/test";

import { belowFooter } from "./screen-fit-helpers";

/**
 * No page scrolls (owner, 2026-12-26, #1043): every route of src/app/routes.tsx has a Pages story
 * here, and at 1280 by 720 and 1512 by 778 neither the white panel of its frame (the shell, the
 * wizard, the pages before sign in) nor the window can scroll more than 2 px, and in the shell no
 * box of the page ends more than 2 px below the top of its footer. A route added
 * without a story here fails the first test. A route that only leads to another (`to`) is
 * covered by the story of the route it opens. The exception (owner, 2026-12-28, #1056): on the
 * routes of TALL the panel scrolls by the height of the top above the tall part and no more, and
 * scrolled to its end, the tall part fills it from its top down to the footer.
 */
const SIZES = [
  { width: 1280, height: 720 },
  { width: 1512, height: 778 },
] as const;

type Cover = { stories: readonly string[] } | { to: string };

/** Each route, by its path in routes.tsx, and the stories that show it with the most in it. */
const ROUTES: Record<string, Cover> = {
  "/": { stories: ["pages-public-home--read-what-the-app-is"] },
  "/privacy": { stories: ["pages-public-privacy--read-how-my-data-is-used"] },
  "/terms": { stories: ["pages-public-terms--read-the-terms"] },
  "/login": { stories: ["pages-sign-in-sign-in--sign-in-with-email"] },
  "/invite/:token": {
    stories: ["pages-sign-in-invitation--set-up-my-account"],
  },
  "/reset/:token": {
    stories: ["pages-sign-in-password-reset--choose-a-new-password"],
  },
  "/welcome": {
    stories: [
      "pages-onboarding-welcome--welcomed-on-first-sign-in",
      "pages-onboarding-welcome--watch-my-profile-take-shape",
      "pages-onboarding-welcome--add-websites-to-search",
      "pages-onboarding-welcome--review-and-start",
    ],
  },
  "/overview": {
    stories: [
      "pages-overview-overview--see-what-needs-you",
      "pages-overview-overview--on-a-busy-day",
    ],
  },
  "/jobs": {
    stories: [
      "pages-jobs-jobs--browse-postings",
      "pages-jobs-jobs--select-a-posting",
      "pages-jobs-jobs--see-the-list-while-a-search-runs",
    ],
  },
  "/jobs/map": {
    stories: [
      "pages-jobs-map--see-where-the-postings-are",
      "pages-jobs-map--see-the-map-under-the-setup-reminder",
      "pages-jobs-map--see-the-map-while-a-search-runs",
    ],
  },
  "/jobs/insights": {
    stories: ["pages-jobs-your-search-in-numbers--see-where-my-search-stands"],
  },
  "/jobs/:id": {
    stories: [
      "pages-jobs-posting--see-everything-about-a-posting",
      "pages-jobs-posting--read-a-long-posting",
      "pages-jobs-posting-with-an-offer--read-the-notes-on-my-offer",
    ],
  },
  "/jobs/:id/documents/:kind": {
    stories: ["pages-documents-posting-document--read-the-written-cv"],
  },
  "/jobs/:id/interview": {
    stories: ["pages-documents-interview-preparation--read-the-preparation"],
  },
  "/discover": { stories: ["pages-discover-discover--like-or-pass-a-posting"] },
  "/documents/templates": {
    stories: ["pages-documents-templates--browse-templates"],
  },
  "/site-profiles/:id": {
    stories: ["pages-applications-site-profile-run--many-sections"],
  },
  "/settings": { to: "/settings/search" },
  "/settings/account": {
    stories: ["pages-settings-account--manage-my-account"],
  },
  "/account": { stories: ["pages-settings-account--from-an-old-link"] },
  "/profile": { stories: ["pages-profile-profile--see-my-whole-profile"] },
  "/profile/experience": {
    stories: ["pages-profile-profile--keep-a-long-career-on-one-screen"],
  },
  "/profile/about": {
    stories: ["pages-profile-profile--read-a-long-about-you"],
  },
  "/profile/contact": {
    stories: ["pages-profile-profile--keep-my-contact-details"],
  },
  "/profile/matching": { to: "/profile/about" },
  "/profile/cv": { to: "/profile" },
  "/profile/cv/:id": { stories: ["pages-profile-cv--open-one-cv"] },
  "/profile/fill": {
    stories: [
      "pages-profile-fill-my-profile--analyze-my-computer-with-a-coding-assistant",
      "pages-profile-fill-my-profile--review-what-the-agent-proposes",
    ],
  },
  "/activity": { stories: ["pages-activity--many-runs"] },
  "/activity/runs/:id": { stories: ["pages-activity--a-long-run"] },
  "/activity/:workflow": {
    stories: ["pages-activity--many-runs-of-one-workflow"],
  },
  "/runs": { to: "/activity" },
  "/runs/:id": { to: "/activity/runs/:id" },
  "/applications": {
    stories: [
      "pages-applications-applications--see-where-every-application-stands",
      "pages-applications-applications--many-applications",
    ],
  },
  "/settings/search": {
    stories: ["pages-settings-search--tell-the-search-what-to-look-for"],
  },
  "/settings/applications": {
    stories: ["pages-settings-applying--limit-companies-and-reuse-answers"],
  },
  "/admin/users": {
    stories: ["pages-admin-users--many-accounts-and-links"],
  },
  "/admin/agents": {
    stories: ["pages-admin-agents--browse-agents-by-category"],
  },
  "/admin/agents/:name": { stories: ["pages-admin-agent--edit-a-long-prompt"] },
  "*": { stories: ["pages-not-found--open-an-unknown-address"] },
};

/** The routes whose important part is TALL (fit-area.tsx), marked `data-tall`. */
const TALL = new Set(["/jobs", "/applications"]);

/** The paths of routes.tsx, absolute: a child path without its slash sits under "/". */
function routePaths(): string[] {
  const file = path.resolve(
    path.dirname(fileURLToPath(import.meta.url)),
    "../src/app/routes.tsx",
  );
  const found = [...readFileSync(file, "utf8").matchAll(/\bpath: "([^"]+)"/g)];
  return found.map(([, route = ""]) =>
    route === "*" || route.startsWith("/") ? route : `/${route}`,
  );
}

test("every route of routes.tsx has its stories here", async ({ request }) => {
  const routes = routePaths();
  expect(routes.length, "routes.tsx is read").toBeGreaterThan(30);
  const missing = routes.filter((route) => !(route in ROUTES));
  expect(missing, "routes with no story in ROUTES").toEqual([]);
  const stale = Object.keys(ROUTES).filter((route) => !routes.includes(route));
  expect(stale, "ROUTES names a route routes.tsx no longer has").toEqual([]);
  for (const [route, cover] of Object.entries(ROUTES)) {
    if (!("to" in cover)) continue;
    const target = ROUTES[cover.to];
    expect(
      target !== undefined && "stories" in target,
      `${route} leads to ${cover.to}, which has stories`,
    ).toBe(true);
  }
  const index = (await (await request.get("/index.json")).json()) as {
    entries: Record<string, unknown>;
  };
  const unknown = Object.values(ROUTES)
    .flatMap((cover) => ("stories" in cover ? cover.stories : []))
    .filter((story) => !(story in index.entries));
  expect(unknown, "stories Storybook does not have").toEqual([]);
});

/** How far the frame's white panel and the window could scroll, in px. */
async function overflow(page: Page) {
  return page.evaluate(() => {
    const over = (element: Element | null) =>
      element ? element.scrollHeight - element.clientHeight : null;
    return {
      panel: over(document.querySelector("[data-scroll-panel]")),
      window: over(document.scrollingElement),
    };
  });
}

/**
 * The tall part: `rest`, how far below the top of the panel's content it starts (the top's height,
 * what the panel may scroll); `top`, where it shows now below the panel's top; `toFooter`, how far
 * above the footer it ends, in px.
 */
async function tallPart(page: Page) {
  const box = await page.evaluate(() => {
    const panel = document.querySelector("[data-scroll-panel]");
    const footer = document.querySelector("[data-scroll-panel] footer");
    const tall = document.querySelector("[data-scroll-panel] [data-tall]");
    if (!panel || !footer || !tall) return null;
    const part = tall.getBoundingClientRect();
    const top = part.top - panel.getBoundingClientRect().top;
    return {
      rest: Math.round(top + panel.scrollTop),
      top: Math.round(top),
      toFooter: Math.round(footer.getBoundingClientRect().top - part.bottom),
    };
  });
  expect(box, "the tall part is on the page").not.toBeNull();
  return box!;
}

for (const size of SIZES) {
  const at = `${String(size.width)} by ${String(size.height)}`;
  test.describe(at, () => {
    test.use({ viewport: size });
    for (const [route, cover] of Object.entries(ROUTES)) {
      if (!("stories" in cover)) continue;
      for (const story of cover.stories) {
        test(`${route} fits the screen (${story})`, async ({ page }) => {
          await page.goto(`/iframe.html?id=${story}&viewMode=story`);
          await expect(
            page.locator("#storybook-root h1").first(),
          ).toBeVisible();
          await page.waitForLoadState("networkidle");
          await expect(page.locator('[data-slot="skeleton"]')).toHaveCount(0);
          await page.evaluate(() => document.fonts.ready);
          const scroll = await overflow(page);
          expect(
            scroll.panel,
            `${route} (${story}) has its frame's white panel`,
          ).not.toBeNull();
          const allowed = TALL.has(route) ? await tallPart(page) : null;
          expect(
            scroll.panel,
            `${route} (${story}) scrolls the content area by ${String(scroll.panel)} px at ${at}`,
          ).toBeLessThanOrEqual((allowed?.rest ?? 0) + 2);
          expect(
            scroll.window,
            `${route} (${story}) scrolls the window by ${String(scroll.window)} px at ${at}`,
          ).toBeLessThanOrEqual(2);
          const under = await belowFooter(page);
          if (under !== null)
            expect(
              under,
              `${route} (${story}) runs ${String(under)} px under the shell's footer at ${at}`,
            ).toBeLessThanOrEqual(2);
          if (!allowed) return;
          await page.evaluate(() => {
            const panel = document.querySelector("[data-scroll-panel]")!;
            panel.scrollTop = panel.scrollHeight;
          });
          const end = await tallPart(page);
          expect(
            Math.abs(end.top),
            `${route} (${story}): the tall part starts at the panel's top once scrolled, at ${at}`,
          ).toBeLessThanOrEqual(2);
          // Down to the footer, less main's bottom padding (1.5rem).
          expect(
            end.toFooter,
            `${route} (${story}): the tall part reaches down to the footer, at ${at}`,
          ).toBeLessThanOrEqual(26);
          expect(end.toFooter).toBeGreaterThanOrEqual(-2);
        });
      }
    }
  });
}
