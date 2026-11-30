import { Suspense, type CSSProperties } from "react";
import { Link, Outlet } from "react-router";

import { Brand } from "@/components/blocks/brand";
import { PageLoading } from "@/components/blocks/page-status";
import { RunEndToasts } from "@/features/agents/components/run-end-toasts";
import { AskToasts } from "@/features/apply/components/ask-toasts";
import { useMe } from "@/features/auth/api/use-me";
import { HealthDot } from "@/features/health/components/health-dot";
import { useIsPhone } from "@/hooks/use-media-query";
import { cn } from "@/lib/utils";

import { BottomNav } from "./bottom-nav";
import { Sidebar } from "./sidebar";
import { ThemeSwitch } from "./theme-switch";
import { UserMenu } from "./user-menu";

/** The height the phone's bottom tab bar takes, safe area included: the page keeps clear of it,
 * and a bar that sticks to the bottom of the page (the bulk bar, a save bar) sits above it. */
const BOTTOM_BAR = "calc(3.5rem + 1px + env(safe-area-inset-bottom))";

/**
 * The signed in frame (#931). A wide screen: one dark frame on the light grey ground, holding the
 * dark sidebar (the navigation, the search of postings, the next search) and the white content
 * panel, whose header holds the theme switch and the account menu. A phone (below `sm`): a header
 * with the app's name, the theme switch and the account menu (which then holds Profile and Admin
 * too), and a bottom tab bar. On every page, a toast says when one of the person's workflow runs
 * ends, and when the apply agent asks for them.
 */
export function AppShell() {
  const { data: user } = useMe();
  const phone = useIsPhone();
  // RequireAuth renders this only with a user; the check keeps the types honest.
  if (!user) return null;
  const admin = user.role === "admin";
  // One tree at every width: crossing `sm` keeps the page mounted, with its drafts.
  return (
    <div className={cn("min-h-dvh", !phone && "p-3 xl:p-6")}>
      <SkipLink />
      <div
        className={cn(
          "flex",
          phone
            ? "min-h-dvh flex-col"
            : "mx-auto min-h-[calc(100dvh-1.5rem)] max-w-[100rem] gap-3 rounded-[1.75rem] bg-frame p-3 xl:min-h-[calc(100dvh-3rem)]",
        )}
      >
        {phone ? null : (
          <div className="sticky top-6 h-[calc(100dvh-3rem)] w-56 shrink-0 overflow-y-auto [scrollbar-width:none] lg:w-60 xl:top-9 xl:h-[calc(100dvh-4.5rem)]">
            <Sidebar admin={admin} />
          </div>
        )}
        <div
          className={cn(
            "flex min-w-0 flex-1 flex-col bg-background",
            phone ? "pb-(--bottom-bar)" : "rounded-[1.375rem]",
          )}
          style={
            phone
              ? ({ "--bottom-bar": BOTTOM_BAR } as CSSProperties)
              : undefined
          }
        >
          <header
            className={cn(
              "flex items-center gap-4",
              phone
                ? "sticky top-0 z-40 h-16 bg-background/95 px-4 backdrop-blur supports-[backdrop-filter]:bg-background/80"
                : "h-18 px-5 pt-2 lg:px-7",
            )}
          >
            {phone ? (
              <Brand to="/overview" className="bg-transparent pl-0" />
            ) : null}
            <div className="ml-auto flex items-center gap-2">
              <ThemeSwitch />
              <UserMenu
                user={user}
                adminLink={phone && admin}
                profileLink={phone}
              />
            </div>
          </header>
          {/* On a phone, right after the header in the page's order: the skip link passes it,
              and Tab reaches it before the page. */}
          {phone ? <BottomNav /> : null}
          <RunEndToasts />
          <AskToasts />
          <main
            id="main"
            tabIndex={-1}
            className="flex-1 px-4 py-6 outline-none sm:px-5 sm:pt-2 sm:pb-10 lg:px-7"
          >
            {/* The header and the navigation stay while a page's code loads. */}
            <Suspense fallback={<PageLoading />}>
              <Outlet />
            </Suspense>
          </main>
          <footer>
            <div className="flex h-12 items-center justify-between gap-4 px-4 sm:px-5 lg:px-7">
              <Link
                to="/privacy"
                className="rounded-md text-xs text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
              >
                Privacy and contact
              </Link>
              <HealthDot />
            </div>
          </footer>
        </div>
      </div>
    </div>
  );
}

function SkipLink() {
  return (
    <a
      href="#main"
      className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-background focus:px-3 focus:py-2 focus:ring-2 focus:ring-ring"
    >
      Skip to content
    </a>
  );
}
