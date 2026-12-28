import { useEffect, useId, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router";

import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { openTab, pathOf, type PageTab } from "@/lib/page-tab";
import { cn } from "@/lib/utils";

export type { PageTab };

/**
 * The views of one area, each at its own address (Jobs: List and Map; Settings: Search, Applying,
 * Account and Admin; Admin: Users and Agents; Profile: its five parts). shadcn Tabs, so arrows move
 * between them and Enter opens one; the page's content is the open tab's panel.
 */
export function PageTabs({
  label,
  tabs,
  fill = false,
  beside,
  children,
}: {
  /** The tab list's accessible name, "Jobs views". */
  label: string;
  tabs: readonly PageTab[];
  /** The open view takes the height the page leaves, as `Page fill`. */
  fill?: boolean;
  /** What every view shares, on the tab list's row after it (the Jobs search), the view closer under it. */
  beside?: ReactNode;
  children: ReactNode;
}) {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const open = openTab(tabs, pathname);
  const current = open ? pathOf(open) : "";
  const listId = useId();
  // On a phone the tabs scroll sideways: keep the open one in view, without moving the page.
  useEffect(() => {
    const list = document.getElementById(listId);
    const open = list?.querySelector('[data-state="active"]');
    if (!list || !open) return;
    const outer = list.getBoundingClientRect();
    const inner = open.getBoundingClientRect();
    list.scrollLeft +=
      inner.left - outer.left - (outer.width - inner.width) / 2;
  }, [listId, current]);
  const list = (
    <TabsList id={listId} aria-label={label}>
      {tabs.map((tab) => (
        <TabsTrigger key={pathOf(tab)} value={pathOf(tab)}>
          {tab.label}
        </TabsTrigger>
      ))}
    </TabsList>
  );
  return (
    <Tabs
      value={current}
      activationMode="manual"
      onValueChange={(path) => {
        const next = tabs.find((tab) => pathOf(tab) === path);
        if (next && path !== pathname) void navigate(next.to);
      }}
      className={cn(beside ? "gap-2" : "gap-4", fill && "min-h-0 flex-1")}
    >
      {beside ? (
        <div className="flex flex-wrap items-center gap-3">
          {list}
          {beside}
        </div>
      ) : (
        list
      )}
      <TabsContent
        value={current}
        className={cn("min-w-0", fill && "flex min-h-0 flex-col")}
      >
        {children}
      </TabsContent>
    </Tabs>
  );
}
