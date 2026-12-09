import { Link, useLocation } from "react-router";

import {
  NavigationMenu,
  NavigationMenuItem,
  NavigationMenuLink,
  NavigationMenuList,
} from "@/components/ui/navigation-menu";

import { NeedsYouDot } from "@/components/shared/apply/needs-person";
import { ActivityCount } from "@/features/agents/components/activity-count";
import { QueueCount } from "@/features/apply/components/queue-count";
import { cn } from "@/lib/utils";

import { isCurrent, PHONE_TABS, type TabCount } from "./main-tabs";

/** A tab's counts, after its label so a screen reader reads them in its name. */
export function TabCounts({ of }: { of: TabCount }) {
  if (of === "activity") return <ActivityCount />;
  return (
    <>
      <QueueCount />
      <NeedsYouDot />
    </>
  );
}

/**
 * The phone's tab bar (below `sm`): five pages with an icon and a label each, on the dark of the
 * sidebar, the current one's icon in the yellow pill, fixed at the bottom of the screen above the
 * safe area. The shell keeps the page clear of it.
 */
export function BottomNav() {
  const { pathname } = useLocation();
  return (
    <NavigationMenu
      aria-label="Main"
      viewport={false}
      className="fixed inset-x-0 bottom-0 z-40 max-w-none border-t border-sidebar-border bg-sidebar pb-[env(safe-area-inset-bottom)] text-sidebar-foreground"
    >
      <NavigationMenuList className="mx-auto grid h-14 w-full max-w-lg grid-cols-5 gap-0">
        {PHONE_TABS.map((item) => {
          const { to, label, icon: Icon, counts } = item;
          const active = isCurrent(item, pathname);
          return (
            <NavigationMenuItem key={to} className="h-full">
              <NavigationMenuLink
                asChild
                active={active}
                className="group relative h-full min-w-0 flex-col justify-center gap-1 rounded-md px-0 text-sidebar-foreground hover:bg-transparent hover:text-sidebar-foreground focus:bg-transparent focus:text-sidebar-foreground focus-visible:ring-2 focus-visible:ring-sidebar-ring data-active:bg-transparent data-active:text-sidebar-foreground data-active:hover:bg-transparent data-active:focus:bg-transparent"
              >
                <Link to={to}>
                  <span
                    aria-hidden="true"
                    className={cn(
                      "flex h-7 w-12 items-center justify-center rounded-full transition-colors",
                      active &&
                        "bg-sidebar-accent text-sidebar-accent-foreground",
                    )}
                  >
                    <Icon className="size-5" />
                  </span>
                  <span
                    className={cn(
                      "max-w-full truncate text-xs leading-none",
                      active ? "font-semibold" : "font-medium",
                    )}
                  >
                    {label}
                  </span>
                  {counts ? (
                    // Over the icon's top right corner; its words stay after the label.
                    <span className="pointer-events-none absolute top-1 left-1/2 flex items-center">
                      <TabCounts of={counts} />
                    </span>
                  ) : null}
                </Link>
              </NavigationMenuLink>
            </NavigationMenuItem>
          );
        })}
      </NavigationMenuList>
    </NavigationMenu>
  );
}
