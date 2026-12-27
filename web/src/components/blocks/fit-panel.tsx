import { useState, type ReactNode } from "react";

import { useFitsScreen } from "@/hooks/use-media-query";
import { useOverflows } from "@/hooks/use-overflows";
import { cn } from "@/lib/utils";

/** A named scrolling region, reached by the keyboard while it overflows, with a ring. */
export const SCROLLER =
  "outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:ring-inset";

/**
 * On a window that fits the screen, the heading row of each Section in a scrolling panel stays at
 * its top, and a control the focus scrolls to stops below such a heading, not under it.
 */
export const STICKY_SECTION_HEADERS =
  "fit:scroll-pt-20 fit:[&_[data-slot=section-header]]:sticky fit:[&_[data-slot=section-header]]:top-0 fit:[&_[data-slot=section-header]]:z-10 fit:[&_[data-slot=section-header]]:bg-background fit:[&_[data-slot=section-header]]:pb-2";

/**
 * The part of a page that takes the height its flex column (or grid cell) leaves and scrolls what
 * it holds inside itself, so what stands above or beside it (a header, tabs, actions) stays in
 * view: the Jobs list's pattern, and the one scrolling block of web/ARCHITECTURE.md, "A page fits
 * the screen". Its content is out of the flow, so it never makes the page taller. It scrolls on a
 * window that fits the screen (`useFitsScreen`, or `fit`); elsewhere its boxes are `contents` (or
 * `plainClassName`) and the shell's panel or the window scrolls the page. The tree is the same
 * either way, so crossing the size keeps forms and drafts mounted.
 */
export function FitPanel({
  fit,
  className,
  plainClassName,
  label,
  labelledBy,
  children,
}: {
  /** Whether it scrolls inside, by default on a window that fits the screen. */
  fit?: boolean;
  /** The classes of the box that scrolls: its own layout, a gap. */
  className?: string;
  /** The classes of that box when it does not scroll; none keeps the content in its parent's layout. */
  plainClassName?: string;
  /** The scrolling region's name, or the id of the heading that names it: without one it is no tab stop. */
  label?: string;
  labelledBy?: string;
  children: ReactNode;
}) {
  const fits = useFitsScreen();
  const scrolls = fit ?? fits;
  const [box, setBox] = useState<HTMLDivElement | null>(null);
  const overflows = useOverflows(scrolls ? box : null);
  const named = scrolls && Boolean(label || labelledBy);
  return (
    <div
      data-slot="fit-panel"
      data-fits={scrolls ? "" : undefined}
      className={scrolls ? "relative min-h-40 min-w-0 flex-1" : "contents"}
    >
      {/* Sideways only past its box, so no scrolling ancestor ever scrolls for its focus rings. */}
      <div
        ref={setBox}
        role={named ? "region" : undefined}
        aria-label={named ? label : undefined}
        aria-labelledby={named ? labelledBy : undefined}
        tabIndex={named && overflows ? 0 : undefined}
        className={
          scrolls
            ? cn(
                "absolute -inset-x-1 inset-y-0 overflow-y-auto p-1",
                SCROLLER,
                STICKY_SECTION_HEADERS,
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
