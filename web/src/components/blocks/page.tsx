import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

import { FitScroll } from "./fit-scroll";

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
  /**
   * Takes the height the page leaves, as `Page fill`. With a rail it is for a wide window
   * (`useFitsScreen`): the rail, `lead` then `aside`, scrolls on its own beside the main column.
   */
  fill?: boolean;
  children: ReactNode;
}) {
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
  if (fill)
    return (
      <div className="@container flex min-h-0 flex-1 flex-col">
        <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)_20rem] gap-5 @6xl:grid-cols-[minmax(0,1fr)_24rem]">
          <div className={cn("flex min-h-0 min-w-0 flex-col gap-5", className)}>
            {children}
          </div>
          <div className="flex min-h-0 min-w-0 flex-col">
            <FitScroll fit className="flex min-w-0 flex-col gap-4">
              {lead}
              {aside ? (
                <aside className="flex min-w-0 flex-col gap-4">{aside}</aside>
              ) : null}
            </FitScroll>
          </div>
        </div>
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
