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

const SMALL = { ...SIDEWAYS, size: { width: 568, height: 320 } };
for (const [what, screen] of [
  ["a phone", SIDEWAYS],
  ["a small phone", SMALL],
] as const)
  test(`the buttons of a question taller than ${what} held sideways are in view from the start`, async ({
    page,
  }) => {
    await open(
      page,
      screen,
      "shared-apply-approve-dialog--email-without-recipient",
    );
    const { height } = screen.size;
    const question = page.getByRole("alertdialog");
    await expect(question).toBeVisible();
    await expect
      .poll(async () => {
        const box = await question.boundingBox();
        return box !== null && box.y >= 0 && box.y + box.height <= height;
      })
      .toBe(true);
    expect(
      await question.evaluate(({ scrollTop, scrollHeight, clientHeight }) => [
        scrollTop,
        scrollHeight > clientHeight,
      ]),
    ).toEqual([0, true]);
    // Nothing scrolled: the button that has the focus is seen.
    await expect(
      question.getByRole("button", { name: "Not yet" }),
    ).toBeFocused();
    const footer = question.locator('[data-slot="alert-dialog-footer"]');
    const buttons = await footer.getByRole("button").all();
    expect(buttons).toHaveLength(2);
    for (const button of buttons)
      await expect(button).toBeInViewport({ ratio: 1 });
    // The rest is read by scrolling, and nothing stays hidden behind the buttons.
    const gap = await question.evaluate((panel) => {
      panel.scrollTop = panel.scrollHeight;
      const [buttons, text] = [...panel.children].reverse();
      return (
        (buttons?.getBoundingClientRect().top ?? 0) -
        (text?.getBoundingClientRect().bottom ?? Infinity)
      );
    });
    expect(gap).toBeGreaterThanOrEqual(15);
    await expect(footer).toBeInViewport({ ratio: 1 });
    const title = question.getByRole("heading").first();
    await expect(title).not.toBeInViewport({ ratio: 1 });
    await title.scrollIntoViewIfNeeded();
    await expect(title).toBeInViewport({ ratio: 1 });
  });

// Real key presses: the focus trap goes from the last control to the first without scrolling.
for (const [width, height] of [
  [844, 390],
  [568, 320],
  [390, 480],
  [1280, 450],
] as const)
  test(`what the keyboard reaches in a question taller than ${width} by ${height} is above its buttons`, async ({
    page,
  }) => {
    await open(
      page,
      { ...UPRIGHT, size: { width, height } },
      "shared-apply-approve-dialog--email-without-recipient",
    );
    const question = page.getByRole("alertdialog");
    const footer = question.locator('[data-slot="alert-dialog-footer"]');
    const cancel = footer.getByRole("button", { name: "Not yet" });
    const focused = question.locator(":focus");
    for (const key of ["Tab", "Shift+Tab"]) {
      await expect(cancel).toBeFocused();
      await question.evaluate((panel) => {
        panel.scrollTop = 0;
      });
      let boxes = 0;
      // Once around the question, back to the button it started from.
      for (let presses = 0; presses < 20; presses++) {
        await page.keyboard.press(key);
        if (await footer.locator(":focus").count()) break;
        await expect(focused).toBeInViewport({ ratio: 1 });
        const [inside, covering] = await Promise.all([
          focused.boundingBox(),
          footer.boundingBox(),
        ]);
        expect(inside!.y + inside!.height).toBeLessThanOrEqual(covering!.y);
        if ((await focused.getAttribute("role")) === "checkbox") boxes++;
      }
      expect(boxes).toBeGreaterThan(0);
    }
  });

test("a box half behind the buttons of a tall question is ticked by one click", async ({
  page,
}) => {
  await open(
    page,
    SIDEWAYS,
    "shared-apply-approve-dialog--email-without-recipient",
  );
  const question = page.getByRole("alertdialog");
  await expect(question.getByRole("button", { name: "Not yet" })).toBeFocused();
  const box = question.getByRole("checkbox").first();
  const edge = await box.evaluate((control) => {
    const panel = control.closest('[role="alertdialog"]')!;
    const footer = panel.querySelector('[data-slot="alert-dialog-footer"]')!;
    const middle = (part: DOMRect) => (part.top + part.bottom) / 2;
    panel.scrollTop +=
      middle(control.getBoundingClientRect()) -
      footer.getBoundingClientRect().top;
    const { left, top } = control.getBoundingClientRect();
    return { x: left + 8, y: top + 4 };
  });
  await page.mouse.click(edge.x, edge.y);
  await expect(box).toBeChecked();
});
