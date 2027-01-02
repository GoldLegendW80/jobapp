import { expect, test, type Locator, type Page } from "@playwright/test";

/**
 * Nothing a person uses sits under a notch or a home indicator (UI27, #1065): Chromium is given
 * the insets of an iPhone (`env(safe-area-inset-*)`), and every control of what is pinned to an
 * edge of the window is measured against the area left. Sizes and insets in CSS pixels.
 */
const UPRIGHT = {
  size: { width: 390, height: 844 },
  insets: { top: 0, left: 0, right: 0, bottom: 34 },
};
const SIDEWAYS = {
  size: { width: 844, height: 390 },
  insets: { top: 0, left: 47, right: 47, bottom: 21 },
};

async function open(
  page: Page,
  { size, insets }: typeof UPRIGHT,
  story: string,
): Promise<void> {
  await page.setViewportSize(size);
  const devtools = await page.context().newCDPSession(page);
  await devtools.send("Emulation.setSafeAreaInsetsOverride", { insets });
  await page.goto(`/iframe.html?id=${story}&viewMode=story`);
}

/** The controls and the title of `part` that reach outside the safe area by a pixel or more, with their box. */
function covered(
  part: Locator,
  { size, insets }: typeof UPRIGHT,
): Promise<string[]> {
  return part.locator("h2, button, a[href], input, textarea").evaluateAll(
    (controls, safe) =>
      controls.flatMap((control) => {
        const box = control.getBoundingClientRect();
        const inside =
          box.left > safe.left - 1 &&
          box.right < safe.right + 1 &&
          box.bottom < safe.bottom + 1;
        const name = control.getAttribute("aria-label") ?? control.textContent;
        return inside || box.width === 0
          ? []
          : [`${name}: ${box.left} to ${box.right}, down to ${box.bottom}`];
      }),
    {
      left: insets.left,
      right: size.width - insets.right,
      bottom: size.height - insets.bottom,
    },
  );
}

test("the setup wizard's bar is above a phone's home indicator", async ({
  page,
}) => {
  for (const [story, action] of [
    ["pages-onboarding-welcome--on-a-phone", "Next"],
    ["pages-onboarding-welcome--review-and-start", "Start"],
  ] as const) {
    await open(page, UPRIGHT, story);
    const bar = page.getByRole("navigation", { name: "Wizard" });
    await expect(
      bar.getByRole("button", { name: action, exact: true }),
    ).toBeVisible();
    await expect.poll(() => covered(bar, UPRIGHT)).toEqual([]);
  }
});

// Polled: a panel slides in from outside the window.
for (const [what, story, control] of [
  [
    "a sheet from the right",
    "shared-profile-history-drawer--one-compared",
    "Restore this version",
  ],
  ["a drawer from the bottom", "components-overlays-drawer--open", "Like"],
  ["an enlarged screenshot", "shared-apply-screenshot--enlarged", "Close"],
] as const)
  test(`${what} is clear of the notch of a phone held sideways`, async ({
    page,
  }) => {
    await open(page, SIDEWAYS, story);
    const panel = page.getByRole("dialog");
    await expect(
      panel.getByRole("button", { name: control, exact: true }),
    ).toBeVisible();
    await expect.poll(() => covered(panel, SIDEWAYS)).toEqual([]);
  });

test("a sheet from each side is clear of the notch of a phone held sideways", async ({
  page,
}) => {
  await open(page, SIDEWAYS, "components-overlays-sheet--sides");
  for (const side of ["left", "right", "top", "bottom"]) {
    await page.getByRole("button", { name: new RegExp(side, "i") }).click();
    const sheet = page.getByRole("dialog");
    await expect(sheet).toBeVisible();
    await expect.poll(() => covered(sheet, SIDEWAYS)).toEqual([]);
    await page.keyboard.press("Escape");
    await expect(sheet).toBeHidden();
  }
});

test("a toast is clear of the notch of a phone held sideways", async ({
  page,
}) => {
  await open(page, SIDEWAYS, "components-feedback-toast--shown");
  const toast = page.locator("[data-sonner-toast]").first();
  await expect(toast).toBeVisible();
  await expect
    .poll(async () => {
      const box = await toast.boundingBox();
      return box ? box.x + box.width : Infinity;
    })
    .toBeLessThanOrEqual(797);
});

test("a question taller than a phone held sideways scrolls to its buttons", async ({
  page,
}) => {
  for (const story of ["email-without-recipient", "long-names"]) {
    await open(page, SIDEWAYS, `shared-apply-approve-dialog--${story}`);
    const question = page.getByRole("alertdialog");
    await expect(question).toBeVisible();
    await expect
      .poll(async () => {
        const box = await question.boundingBox();
        return box !== null && box.y >= 0 && box.y + box.height <= 390;
      })
      .toBe(true);
    for (const part of [
      question.getByRole("button", { name: "Not yet" }),
      question.getByRole("heading").first(),
    ]) {
      await part.scrollIntoViewIfNeeded();
      await expect(part).toBeInViewport({ ratio: 1 });
    }
  }
});
