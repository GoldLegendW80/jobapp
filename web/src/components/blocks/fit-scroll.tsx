import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/**
 * The part of a page that fits the screen (`useFitsScreen`): it takes the height its flex column
 * leaves and scrolls its content inside, so what sits above or beside it, a header and its
 * actions, stays in view. Its content is laid out out of the flow, so it never makes the page
 * taller. Without `fit` it is a plain box and the panel scrolls the page.
 */
export function FitScroll({
  fit,
  className,
  children,
}: {
  fit: boolean;
  /** The classes of the box that holds the content: its own layout, a gap. */
  className?: string;
  children: ReactNode;
}) {
  if (!fit) return <div className={className}>{children}</div>;
  return (
    <div data-fit-scroll="" className="relative min-h-40 flex-1">
      {/* The 4 px around keep the focus rings of the controls at its edges in view. */}
      <div className={cn("absolute -inset-1 overflow-y-auto p-1", className)}>
        {children}
      </div>
    </div>
  );
}
