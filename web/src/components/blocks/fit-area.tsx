import type { ReactNode } from "react";

import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { cn } from "@/lib/utils";

/**
 * The room a page leaves under its header on a wide screen (from `lg`): its children are laid out
 * inside it, so the page fits the panel, and what is too long scrolls in a `FitColumn` of its own
 * with what stands above it kept in view. Below `lg` they flow and the page scrolls, as on a phone.
 * Its page is `Page fill`. A page whose body is a main column and a side rail uses `PageBody fill`
 * instead; this is for the others (tabs, a column on the left, figures above the panels).
 */
export function FitArea({
  className,
  children,
}: {
  className?: string;
  children: ReactNode;
}) {
  return (
    <div className="flex min-w-0 flex-col lg:relative lg:min-h-64 lg:flex-1">
      <div
        data-slot="fit-area"
        // Scrolls itself when what stands above its panels is taller than the room, never the shell.
        className={cn(
          "flex min-w-0 flex-col gap-4 lg:absolute lg:inset-0 lg:overflow-y-auto",
          className,
        )}
      >
        {children}
      </div>
    </div>
  );
}

/** The heading row of each Section in a scrolling panel stays at its top while the section scrolls. */
export const STICKY_HEADERS =
  "lg:[&_section[aria-labelledby]>div:first-child]:sticky lg:[&_section[aria-labelledby]>div:first-child]:top-0 lg:[&_section[aria-labelledby]>div:first-child]:z-10 lg:[&_section[aria-labelledby]>div:first-child]:bg-background lg:[&_section[aria-labelledby]>div:first-child]:pb-2";

/**
 * A panel of a FitArea that takes the height left and scrolls what it holds, as the Jobs list
 * does; the heading and actions of a Section inside stay in view.
 */
export function FitColumn({
  className,
  label,
  children,
}: {
  className?: string;
  /** Its accessible name, when the panel is a region of its own. */
  label?: string;
  children: ReactNode;
}) {
  return (
    <div
      data-slot="fit-scroll"
      role={label ? "region" : undefined}
      aria-label={label}
      // Positioned, so absolute `sr-only` text is clipped here; children unshrunk, so a clipping card keeps its height.
      className={cn(
        "relative flex min-w-0 flex-col gap-5 *:shrink-0 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1",
        STICKY_HEADERS,
        className,
      )}
    >
      {children}
    </div>
  );
}

export interface FitTab {
  value: string;
  label: ReactNode;
  content: ReactNode;
}

/**
 * The views of one page that do not each have an address (a run's log and graph, the groups of
 * Applications): shadcn Tabs whose open panel takes the height left in a FitArea and scrolls.
 * Every panel stays mounted, so typing, a live view and a scroll position survive a switch.
 */
export function FitTabs({
  label,
  tabs,
  value,
  onValueChange,
  className,
}: {
  /** The tab list's accessible name. */
  label: string;
  tabs: readonly FitTab[];
  value: string;
  onValueChange: (value: string) => void;
  className?: string;
}) {
  return (
    <Tabs
      value={value}
      onValueChange={onValueChange}
      className={cn("min-w-0 gap-3 lg:min-h-0 lg:flex-1", className)}
    >
      <TabsList aria-label={label} className="shrink-0">
        {tabs.map((tab) => (
          <TabsTrigger key={tab.value} value={tab.value}>
            {tab.label}
          </TabsTrigger>
        ))}
      </TabsList>
      {tabs.map((tab) => (
        <TabsContent
          key={tab.value}
          value={tab.value}
          forceMount
          className={cn(
            "relative flex min-w-0 flex-col gap-5 data-[state=inactive]:hidden lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1",
            STICKY_HEADERS,
          )}
        >
          {tab.content}
        </TabsContent>
      ))}
    </Tabs>
  );
}
