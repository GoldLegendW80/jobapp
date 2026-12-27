import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/**
 * The frame of every signed-in page, in this order: PageHeader, PageTabs when the area has
 * several views, then PageBody. It spans the panel's full width, at every window width and sets the rhythm between them.
 */
export function Page({
  fill = false,
  children,
}: {
  /** Takes the height the panel leaves, for a page whose panes fit the window (Jobs). */
  fill?: boolean;
  children: ReactNode;
}) {
  return (
    <div
      className={cn(
        "flex w-full flex-col gap-4 sm:gap-5",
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
  /** Takes the height the page leaves, as `Page fill`. With a side rail, from `sm` up the main
   * column and the rail each scroll on their own, so the panel of the shell never does. */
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

/** The classes of a column that scrolls on its own beside the other, in a body that fills. */
const SCROLLS = "@4xl:min-h-0 @4xl:overflow-y-auto @4xl:pr-1";

/**
 * PageBody `fill` with a side rail. The box takes the height the page leaves and its content is
 * laid over it and clipped, so a long column never makes the page taller (the Jobs panes' way). Side by side
 * the main column and the rail (lead, then aside) scroll each on their own; stacked, in a narrow
 * body, the lead comes first and the whole body scrolls in the box. A phone scrolls the window.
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
  return (
    <div className="@container sm:relative sm:min-h-0 sm:flex-1 sm:overflow-hidden">
      <div className="flex flex-col gap-5 sm:absolute sm:inset-0 sm:overflow-y-auto @4xl:grid @4xl:grid-cols-[minmax(0,1fr)_20rem] @4xl:grid-rows-1 @4xl:gap-y-0 @4xl:overflow-visible @6xl:grid-cols-[minmax(0,1fr)_24rem]">
        <div
          className={cn(
            "contents @4xl:col-start-2 @4xl:row-start-1 @4xl:flex @4xl:flex-col @4xl:gap-4",
            SCROLLS,
          )}
        >
          {lead ? (
            <div className="order-1 flex min-w-0 flex-col gap-4 @4xl:order-none">
              {lead}
            </div>
          ) : null}
          {aside ? (
            <aside className="order-3 flex min-w-0 flex-col gap-4 @4xl:order-none">
              {aside}
            </aside>
          ) : null}
        </div>
        <div
          className={cn(
            "order-2 flex min-w-0 flex-col gap-5 @4xl:order-none @4xl:col-start-1 @4xl:row-start-1",
            SCROLLS,
            className,
          )}
        >
          {children}
        </div>
      </div>
    </div>
  );
}
