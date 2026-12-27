import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/**
 * The part of a page that fits the screen (`useFitsScreen`): it takes the height its flex column
 * leaves and scrolls its content inside, so what sits above or beside it, a header and its
 * actions, stays in view. Its content is laid out out of the flow, so it never makes the page
 * taller. Without `fit` its boxes are `contents` (or `plainClassName`) and the panel scrolls the
 * page; the tree is the same either way, so crossing the width keeps forms and drafts mounted.
 */
export function FitScroll({
  fit,
  className,
  plainClassName,
  label,
  labelledBy,
  children,
}: {
  fit: boolean;
  /** The classes of the box that scrolls: its own layout, a gap. */
  className?: string;
  /** The classes of that box without `fit`; none keeps the content in its parent's layout. */
  plainClassName?: string;
  /** The scrolling region's name, or the id of the heading that names it. */
  label?: string;
  labelledBy?: string;
  children: ReactNode;
}) {
  return (
    <div
      data-fit-scroll={fit ? "" : undefined}
      className={fit ? "relative min-h-40 flex-1" : "contents"}
    >
      {/* Sideways only past its box, so no scrolling ancestor ever scrolls for it. */}
      <div
        role={fit ? "region" : undefined}
        aria-label={fit ? label : undefined}
        aria-labelledby={fit ? labelledBy : undefined}
        tabIndex={fit ? 0 : undefined}
        className={
          fit
            ? cn(
                "absolute -inset-x-1 inset-y-0 overflow-y-auto p-1 outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:ring-inset",
                className,
              )
            : (plainClassName ?? "contents")
        }
      >
        {children}
      </div>
    </div>
  );
}
