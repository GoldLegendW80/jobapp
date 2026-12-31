import { Suspense, type CSSProperties } from "react";
import { Link, Outlet } from "react-router";

import { Brand } from "@/components/blocks/brand";
import { PageLoading } from "@/components/blocks/page-status";
import { ScrollPanel } from "@/components/blocks/scroll-panel";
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
 * The signed in frame (#931). A wide screen: one dark frame filling the window exactly, holding the
 * dark sidebar (the navigation, the search of postings, the next search) and the white content
 * panel, whose header holds the theme switch and the account menu. On a window that fits the
 * screen (`fit:`, 1280 by 640 and more) the page takes the height left and its long parts scroll
 * in their own panels (web/ARCHITECTURE.md, "A page fits the screen"); the panel keeps its scroll
 * only as a fallback for data longer than the stories, which e2e/screen-fit-routes.spec.ts keeps
 * unused. On a smaller window the panel scrolls the page inside the frame. A phone (below `sm`): the window scrolls the page, under a header
 * with the app's name, the theme switch and the account menu (which then holds Profile and Settings), and a bottom tab bar. On every page, a toast says when one of the person's workflow runs
 * ends, and when the apply agent asks for them.
 */
export function AppShell() {
  const { data: user } = useMe();
  const phone = useIsPhone();
  // RequireAuth renders this only with a user; the check keeps the types honest.
  if (!user) return null;
  // One tree at every width: crossing `sm` keeps the page mounted, with its drafts.
  return (
    <div className="min-h-dvh">
      <SkipLink />
      <div
        className={cn(
          "flex",
          phone ? "min-h-dvh flex-col" : "h-dvh gap-3 bg-frame frame-inset",
        )}
      >
        {phone ? null : (
          <div className="w-56 shrink-0 overflow-y-auto [scrollbar-width:none] lg:w-60">
            <Sidebar />
          </div>
        )}
        <ScrollPanel
          scrolls={!phone}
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
                ? "sticky top-0 z-40 h-14 bg-background/95 px-4 backdrop-blur supports-[backdrop-filter]:bg-background/80"
                : "h-14 px-5 pt-1 lg:px-6",
            )}
          >
            {phone ? <Brand className="bg-transparent pl-0" /> : null}
            <div className="ml-auto flex items-center gap-2">
              <ThemeSwitch />
              <UserMenu user={user} navigation={phone} />
            </div>
          </header>
          {/* On a phone, right after the header in the page's order: the skip link passes it,
              and Tab reaches it before the page. */}
          {phone ? <BottomNav /> : null}
          <RunEndToasts />
          <AskToasts />
          {/* Never min-h-0: a page taller than its room scrolls the panel instead of running under the footer. */}
          {/* --panel-room: the panel's height (the window less the frame's inset) less the footer (h-10) and main's sm:pb-6, for TALL. */}
          <main
            id="main"
            tabIndex={-1}
            className="flex flex-1 flex-col px-4 py-4 outline-none [--panel-room:calc(100dvh-4rem-var(--frame-top,0.75rem)-var(--frame-bottom,0.75rem))] sm:px-5 sm:pt-1 sm:pb-6 lg:px-6"
          >
            {/* The header and the navigation stay while a page's code loads. */}
            <Suspense fallback={<PageLoading />}>
              <Outlet />
            </Suspense>
          </main>
          <footer>
            <div className="flex h-10 items-center justify-between gap-4 px-4 sm:px-5 lg:px-6">
              <Link
                to="/privacy"
                className="rounded-md text-xs text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
              >
                Privacy and contact
              </Link>
              <HealthDot />
            </div>
          </footer>
        </ScrollPanel>
      </div>
    </div>
  );
}

function SkipLink() {
  return (
    <a
      href="#main"
      className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-[max(0.5rem,env(safe-area-inset-left))] focus:z-50 focus:rounded-md focus:bg-background focus:px-3 focus:py-2 focus:ring-2 focus:ring-ring"
    >
      Skip to content
    </a>
  );
}
