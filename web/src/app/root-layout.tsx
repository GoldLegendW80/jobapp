import { lazy, Suspense } from "react";
import { Outlet, ScrollRestoration } from "react-router";

import { AppNotices } from "@/app/app-notices";
import { PageLoading } from "@/components/blocks/page-status";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { AuthProvider } from "@/features/auth/components/auth-provider";

// Development only (and not in tests): the production build leaves the import out entirely.
const DevFeedback =
  import.meta.env.DEV && import.meta.env.MODE !== "test"
    ? lazy(() =>
        import("./dev-feedback").then((m) => ({ default: m.DevFeedback })),
      )
    : null;

/**
 * What every page shares: the session, one provider for every Tooltip, the toasts, the notices
 * about the app itself (offline, a new version) and the scroll position. Scroll: a new page opens
 * at its top, and Back to a page seen before returns to where it was left, kept per path, so a
 * change of the filters in the address keeps it too. This is the window's, which scrolls the page
 * on a phone; on a wide screen the frame's panel does the same (`ScrollPanel`).
 */
export function RootLayout() {
  return (
    <AuthProvider>
      <TooltipProvider>
        <Suspense fallback={<PageLoading />}>
          <Outlet />
        </Suspense>
        <Toaster />
        <AppNotices />
        <ScrollRestoration getKey={(location) => location.pathname} />
        {DevFeedback ? (
          <Suspense fallback={null}>
            <DevFeedback />
          </Suspense>
        ) : null}
      </TooltipProvider>
    </AuthProvider>
  );
}
