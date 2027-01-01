import { BriefcaseBusiness, LogOut } from "lucide-react";
import type { ReactNode } from "react";

import { FitPanel } from "@/components/blocks/fit-panel";
import { ScrollPanel } from "@/components/blocks/scroll-panel";
import { Button } from "@/components/ui/button";
import { useMe } from "@/features/auth/api/use-me";
import { useAuth } from "@/features/auth/helpers/auth-context";
import { APP_NAME } from "@/hooks/use-title";
import { useIsPhone } from "@/hooks/use-media-query";
import { cn } from "@/lib/utils";

/**
 * The wizard's own frame, in the shell's look (#931) without its navigation: no page of the app
 * is reached from it but through Sign out (owner, 2026-11-30); a help link to another site, such as
 * the Anthropic Console, opens in a new tab. A wide screen: the dark frame fills the window exactly and holds a dark column (the
 * app's mark, `rail`: the steps, and who is signed in with Sign out at its foot) and the white
 * panel, which scrolls the step inside the frame. A phone: the window scrolls the page, under a
 * header with the mark and Sign out.
 */
export function WizardFrame({
  rail,
  children,
}: {
  rail?: ReactNode;
  children: ReactNode;
}) {
  const phone = useIsPhone();
  return (
    <div className="min-h-dvh">
      <div
        className={cn(
          "flex",
          phone
            ? "min-h-dvh flex-col bg-background"
            : "h-dvh gap-3 bg-frame frame-inset",
        )}
      >
        {phone ? null : (
          <div className="w-56 shrink-0 overflow-y-auto [scrollbar-width:none] lg:w-60">
            <div className="flex h-full flex-col gap-6 px-3 py-4 text-sidebar-foreground">
              <Mark className="px-1.5 text-lg" />
              {rail}
              <SignedIn />
            </div>
          </div>
        )}
        <ScrollPanel
          scrolls={!phone}
          className={cn(
            "flex min-w-0 flex-1 flex-col bg-background",
            !phone && "rounded-[1.375rem]",
          )}
        >
          {phone ? (
            <header className="sticky top-0 z-40 flex h-16 items-center gap-4 bg-background/95 px-4 backdrop-blur supports-[backdrop-filter]:bg-background/80">
              <Mark />
              <SignOut className="ml-auto" />
            </header>
          ) : null}
          <main
            id="main"
            tabIndex={-1}
            className="flex-1 px-4 py-6 outline-none sm:px-5 sm:pt-8 sm:pb-10 lg:px-7 fit:flex fit:min-h-0 fit:flex-col"
          >
            {/* A long step scrolls here, its bar at the bottom in view, never the panel. */}
            <FitPanel label="Setup step">{children}</FitPanel>
          </main>
        </ScrollPanel>
      </div>
    </div>
  );
}

/** The app's mark and name, as in the shell, but no link: the wizard has no way out. */
function Mark({ className }: { className?: string }) {
  return (
    <span
      className={cn(
        "flex w-fit items-center gap-2 py-1.5 text-base font-semibold tracking-tight",
        className,
      )}
    >
      <span
        aria-hidden="true"
        className="flex size-8 items-center justify-center rounded-full bg-brand text-brand-foreground"
      >
        <BriefcaseBusiness className="size-4" />
      </span>
      {APP_NAME}
    </span>
  );
}

/** The dark column's foot: who is signed in, and Sign out. */
function SignedIn() {
  const me = useMe();
  return (
    <section
      aria-label="Your account"
      className="mt-auto flex flex-col gap-3 rounded-xl bg-sidebar-muted p-3.5"
    >
      <div className="flex min-w-0 flex-col">
        <span className="truncate text-[15px] font-semibold">
          {me.data?.name || me.data?.email}
        </span>
        {me.data?.name ? (
          <span className="truncate text-[13px] text-sidebar-muted-foreground">
            {me.data.email}
          </span>
        ) : null}
      </div>
      <SignOut dark />
    </section>
  );
}

function SignOut({
  dark = false,
  className,
}: {
  dark?: boolean;
  className?: string;
}) {
  const { signOut, signingOut } = useAuth();
  return (
    <Button
      variant="outline"
      disabled={signingOut}
      onClick={() => {
        signOut();
      }}
      className={cn(
        dark &&
          "w-full border-sidebar-border bg-transparent text-sidebar-foreground hover:bg-sidebar-border hover:text-sidebar-foreground focus-visible:ring-sidebar-ring dark:bg-transparent",
        className,
      )}
    >
      <LogOut aria-hidden="true" />
      {signingOut ? "Signing out" : "Sign out"}
    </Button>
  );
}
