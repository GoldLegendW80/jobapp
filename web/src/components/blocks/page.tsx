import { useState, type ReactNode } from "react";

import { useOverflows } from "@/hooks/use-overflows";
import { cn } from "@/lib/utils";

import { SCROLLER, STICKY_SECTION_HEADERS } from "./fit-panel";

/**
 * The frame of every signed-in page, in this order: PageHeader, PageTabs when the area has
 * several views, then PageBody. It spans the panel's full width, at every window width and sets the rhythm between them.
 */
export function Page({
  fill = false,
  compact = false,
  children,
}: {
  /** Takes the height the panel leaves, for a page whose panes fit the window (Jobs), never less
   * than the floors of its blocks: the shell's `main` does not shrink below them. */
  fill?: boolean;
  /** Tighter rows, for a page whose top must leave the most room to what is under it (Jobs). */
  compact?: boolean;
  children: ReactNode;
}) {
  return (
    <div
      className={cn(
        "flex w-full flex-col",
        compact ? "gap-3" : "gap-4 sm:gap-5",
        fill && "min-h-0 flex-1",
      )}
    >
      {children}
    </div>
  );
}

/**
 * The content of a page: its sections in one column, and with `aside` a side rail on the right
 * for what accompanies them (status, facts, help). `lead` opens the rail and, on a narrow body,
 * comes before the main column: it is for what the person must reach first (Apply on a posting).
 * The split follows the width the body gets, not the window's, so the same composition stacks in
 * a narrow pane.
 */
export function PageBody({
  lead,
  aside,
  className,
  fill = false,
  children,
}: {
  lead?: ReactNode;
  aside?: ReactNode;
  className?: string;
  /** Takes the height the page leaves, as `Page fill`. With a side rail, on a window that fits the
   * screen the main column and the rail each scroll on their own, so the shell's panel does not. */
  fill?: boolean;
  children: ReactNode;
}) {
  if (fill && (aside || lead))
    return (
      <FillColumns lead={lead} aside={aside} className={className}>
        {children}
      </FillColumns>
    );
  if (!aside && !lead)
    return (
      <div
        className={cn(
          "flex min-w-0 flex-col gap-5",
          fill && "min-h-0 flex-1",
          className,
        )}
      >
        {children}
      </div>
    );
  return (
    <div className="@container">
      <div className="grid items-start gap-5 @4xl:grid-cols-[minmax(0,1fr)_20rem] @4xl:grid-rows-[auto_1fr] @4xl:gap-y-4 @6xl:grid-cols-[minmax(0,1fr)_24rem]">
        {lead ? (
          <div className="flex min-w-0 flex-col gap-4 @4xl:col-start-2 @4xl:row-start-1">
            {lead}
          </div>
        ) : null}
        <div
          className={cn(
            "flex min-w-0 flex-col gap-5 @4xl:col-start-1 @4xl:row-span-2 @4xl:row-start-1",
            className,
          )}
        >
          {children}
        </div>
        {aside ? (
          <aside
            className={cn(
              "flex min-w-0 flex-col gap-4 @4xl:col-start-2",
              lead ? "@4xl:row-start-2" : "@4xl:row-start-1",
            )}
          >
            {aside}
          </aside>
        ) : null}
      </div>
    </div>
  );
}

/**
 * PageBody `fill` with a side rail, in the DOM order lead, main column, aside at every width. The
 * box takes the height the page leaves, 16rem at least, and its content is laid over it and
 * clipped, so a long column never makes the page taller (the Jobs panes' way). Side by side the
 * box scrolls the rail while the main column stays in place, `100cqh` high, and scrolls on its
 * own, its Section headings in view; stacked, in a narrow body, the whole body scrolls in the box.
 * Below the size that fits the screen the columns flow and the shell's panel (a phone: the window)
 * scrolls the page. Each scrolling column is a tab stop only while it overflows.
 */
function FillColumns({
  lead,
  aside,
  className,
  children,
}: {
  lead?: ReactNode;
  aside?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  const [body, setBody] = useState<HTMLDivElement | null>(null);
  const [main, setMain] = useState<HTMLDivElement | null>(null);
  const bodyOverflows = useOverflows(body);
  const mainOverflows = useOverflows(main);
  return (
    // The floor is the flex basis, not a min-height: Chrome sizes 100cqh before a min-height applies.
    <div className="@container fit:relative fit:flex-[1_0_16rem] fit:overflow-hidden fit:[container-type:size]">
      <div
        ref={setBody}
        role="region"
        aria-label="Page body"
        tabIndex={bodyOverflows ? 0 : undefined}
        className={cn(
          "flex flex-col gap-5 fit:absolute fit:inset-0 fit:overflow-y-auto @4xl:grid @4xl:grid-cols-[minmax(0,1fr)_20rem] @4xl:grid-rows-[auto_1fr] @4xl:gap-y-4 fit:@4xl:pr-1 @6xl:grid-cols-[minmax(0,1fr)_24rem]",
          SCROLLER,
        )}
      >
        {lead ? (
          <div className="flex min-w-0 flex-col gap-4 @4xl:col-start-2 @4xl:row-start-1">
            {lead}
          </div>
        ) : null}
        <div
          ref={setMain}
          role="region"
          aria-label="Main column"
          tabIndex={mainOverflows ? 0 : undefined}
          className={cn(
            "flex min-w-0 flex-col gap-5 @4xl:col-start-1 @4xl:row-span-2 @4xl:row-start-1 fit:@4xl:sticky fit:@4xl:top-0 fit:@4xl:h-[100cqh] fit:@4xl:min-h-0 fit:@4xl:self-start fit:@4xl:overflow-y-auto fit:@4xl:overscroll-contain fit:@4xl:pr-1",
            SCROLLER,
            STICKY_SECTION_HEADERS,
            className,
          )}
        >
          {children}
        </div>
        {aside ? (
          <aside
            className={cn(
              "flex min-w-0 flex-col gap-4 @4xl:col-start-2",
              lead ? "@4xl:row-start-2" : "@4xl:row-start-1",
            )}
          >
            {aside}
          </aside>
        ) : null}
      </div>
    </div>
  );
}
