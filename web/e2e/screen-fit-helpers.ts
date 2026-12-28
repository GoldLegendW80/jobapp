import type { Page } from "@playwright/test";

/**
 * How far below the top of the shell's footer the deepest box of `main` ends, in px (0 or less
 * when nothing reaches it), or null without the shell. A page that shrinks below its content paints
 * over the footer while the panel does not scroll, which an overflow measure cannot see. A box
 * counts as far as the boxes that clip or scroll it show it; a fixed one does not count.
 */
export async function belowFooter(page: Page): Promise<number | null> {
  return page.evaluate(() => {
    const main = document.querySelector("[data-scroll-panel] main");
    const footer = document.querySelector("[data-scroll-panel] footer");
    if (!main || !footer) return null;
    let deepest = Number.NEGATIVE_INFINITY;
    const walk = (element: Element, clip: number) => {
      const style = getComputedStyle(element);
      if (style.display === "none" || style.position === "fixed") return;
      const box = element.getBoundingClientRect();
      if (box.width > 0 && box.height > 0 && style.visibility !== "hidden")
        deepest = Math.max(deepest, Math.min(box.bottom, clip));
      const inner =
        style.overflowY === "visible" ? clip : Math.min(clip, box.bottom);
      for (const child of element.children) walk(child, inner);
    };
    for (const child of main.children) walk(child, Number.POSITIVE_INFINITY);
    return Math.round(deepest - footer.getBoundingClientRect().top);
  });
}
