import type { ReactNode } from "react";

import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { cn } from "@/lib/utils";

import { STICKY_SECTION_HEADERS } from "./fit-panel";

/**
 * The room a page leaves under its header on a window that fits the screen (`fit:`): its children
 * are laid out inside it, so the page fits the panel, and what is too long scrolls in a `FitPanel`
 * or a `FitTabs` panel of its own with what stands above it kept in view. Elsewhere they flow and
 * the page scrolls. Its page is `Page fill`. A page whose body is a main column and a side rail
 * uses `PageBody fill` instead; this is for the others (tabs, columns, figures above the panels).
 */
export function FitArea({
  className,
  children,
}: {
  className?: string;
  children: ReactNode;
}) {
  return (
    <div className="flex min-w-0 flex-col fit:relative fit:min-h-64 fit:flex-1">
      <div
        data-slot="fit-area"
        // Scrolls itself when what stands above its panels is taller than the room, never the shell.
        className={cn(
          "flex min-w-0 flex-col gap-4 fit:absolute fit:inset-0 fit:overflow-y-auto",
          className,
        )}
      >
        {children}
      </div>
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
 * Applications): shadcn Tabs whose open panel takes the height left in a FitArea and scrolls
 * there, Section headings in view.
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
      className={cn("min-w-0 gap-3 fit:min-h-0 fit:flex-1", className)}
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
            "relative flex min-w-0 flex-col gap-5 data-[state=inactive]:hidden fit:min-h-0 fit:flex-1 fit:overflow-y-auto fit:pr-1",
            STICKY_SECTION_HEADERS,
          )}
        >
          {tab.content}
        </TabsContent>
      ))}
    </Tabs>
  );
}
