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
  // One tree with or without `fill`: crossing the width keeps the forms of the page mounted.
  // With `fill`, the lead opens the rail and scrolls with it.
  return (
    <div className={cn("@container", fill && "flex min-h-0 flex-1 flex-col")}>
      <div
        className={cn(
          "grid gap-5 @4xl:grid-cols-[minmax(0,1fr)_20rem] @6xl:grid-cols-[minmax(0,1fr)_24rem]",
          fill
            ? "min-h-0 flex-1 items-stretch @4xl:grid-rows-[minmax(0,1fr)]"
            : "items-start @4xl:grid-rows-[auto_1fr] @4xl:gap-y-4",
        )}
      >
        {lead && !fill ? (
          <div className="flex min-w-0 flex-col gap-4 @4xl:col-start-2 @4xl:row-start-1">
            {lead}
          </div>
        ) : null}
        <div
          className={cn(
            "flex min-w-0 flex-col gap-5 @4xl:col-start-1 @4xl:row-start-1",
            fill ? "min-h-0" : "@4xl:row-span-2",
            className,
          )}
        >
          {children}
        </div>
        {aside || (lead && fill) ? (
          <aside
            className={cn(
              "flex min-w-0 flex-col gap-4 @4xl:col-start-2",
              lead && !fill ? "@4xl:row-start-2" : "@4xl:row-start-1",
              fill && "min-h-0",
            )}
          >
            <FitScroll fit={fill} className="flex min-w-0 flex-col gap-4">
              {fill ? lead : null}
              {aside}
            </FitScroll>
          </aside>
        ) : null}
      </div>
    </div>
  );
}
