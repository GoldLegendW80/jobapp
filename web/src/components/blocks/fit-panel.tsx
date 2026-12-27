import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/**
 * The part of a page that takes the height the page leaves and scrolls inside itself, so the
 * page around it (its header, its tabs, its actions) fits the screen and stays in view: the Jobs
 * list's pattern. Its content is out of the flow (absolute), so it never makes the page taller.
 * A phone scrolls the window, so there it stays in the flow. The page must fill the panel
 * (`Page fill`, `PageTabs fill`) for it to get a height.
 */
export function FitPanel({
  label,
  className,
  children,
}: {
  /** Names the panel as a region a keyboard can reach, when nothing in it takes the focus. */
  label?: string;
  /** The scrolling content's own classes, after `flex flex-col gap-4`. */
  className?: string;
  children: ReactNode;
}) {
  return (
    <div
      data-fit-panel=""
      className="flex min-w-0 flex-col sm:relative sm:-m-1 sm:min-h-64 sm:flex-1"
    >
      <div
        role={label ? "region" : undefined}
        aria-label={label}
        tabIndex={label ? 0 : undefined}
        // Padded by the margin it takes back: focus rings and card edges are not cut.
        className={cn(
          "flex flex-col gap-4 rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-ring sm:absolute sm:inset-0 sm:overflow-y-auto sm:p-1",
          className,
        )}
      >
        {children}
      </div>
    </div>
  );
}
