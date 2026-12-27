import { useId, type ReactNode } from "react";
import { useLocation } from "react-router";

import { Page } from "@/components/blocks/page";
import { PageHeader } from "@/components/blocks/page-header";
import { PageTabs } from "@/components/blocks/page-tabs";
import { Card, CardContent } from "@/components/ui/card";
import { useMe } from "@/features/auth/api/use-me";
import { openTab, type PageTab } from "@/lib/page-tab";
import { cn } from "@/lib/utils";

interface SettingsTab extends PageTab {
  /** What the view is for, in one line under the tabs. */
  purpose: string;
}

/** The views of Settings, each at its own address (owner, 2026-11-05: "search setting should be
 * in the settings of the user"; 2026-12-14: one Settings for the search, applying and the
 * account, #1004). The Profile stays apart: it is who the person is. */
const SETTINGS_TABS: readonly SettingsTab[] = [
  {
    to: "/settings/search",
    label: "Search",
    purpose:
      "What the search looks for and where, and the fit a posting needs to be kept.",
  },
  {
    to: "/settings/applications",
    label: "Applying",
    purpose:
      "What Apply and a Like do, the limits per company, and the answers forms reuse.",
  },
  {
    to: "/settings/account",
    label: "Account",
    purpose:
      "The model key your assistants run on, how you sign in, and the services the app reads for you.",
  },
];

/** The admin's view, after the others, current on every admin page. */
const ADMIN_TAB: SettingsTab = {
  to: "/admin/users",
  section: "/admin",
  label: "Admin",
  purpose: "Who can sign in, and how the app's agents run.",
};

/**
 * Settings: one header, the views as tabs that change the address (Search, Applying, Account, and
 * Admin for an admin), the open view's purpose in one line, then its body. `actions` are the open
 * view's own (History on Search, the setup wizard on Account, Invite someone on Admin, Users).
 * The body takes the height the header and the tabs leave: what is longer scrolls in its own
 * panel (`FitPanel`, `Parts`), so the page fits the screen.
 */
export function SettingsFrame({
  actions,
  children,
}: {
  actions?: ReactNode;
  children: ReactNode;
}) {
  const { pathname } = useLocation();
  const { data: user } = useMe();
  const tabs =
    user?.role === "admin" ? [...SETTINGS_TABS, ADMIN_TAB] : SETTINGS_TABS;
  const open = openTab(tabs, pathname);
  return (
    <Page fill>
      <PageHeader
        title="Settings"
        description="How the search works, how the app applies for you, and your account."
        actions={actions}
      />
      <PageTabs label="Settings" tabs={tabs} fill>
        <div className="flex min-h-0 flex-1 flex-col gap-4">
          <p className="max-w-prose text-sm text-muted-foreground">
            {open?.purpose}
          </p>
          {children}
        </div>
      </PageTabs>
    </Page>
  );
}

/**
 * One group of settings on one card: its name, its purpose and its own actions at the top, its
 * controls under them, at most 48rem wide so fields and lines stay readable. In `SettingsColumns`
 * the cards flow in two columns on a wide screen. Used by Settings and by the Account page.
 */
export function SettingsSection({
  title,
  description,
  actions,
  className,
  children,
}: {
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  /** The card content's own classes, after `flex max-w-3xl flex-col gap-4`. */
  className?: string;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="min-w-0 break-inside-avoid">
      <Card className="gap-3">
        <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 px-4">
          <div className="flex min-w-0 flex-1 basis-56 flex-col gap-0.5">
            <h2 id={id} className="text-base font-medium tracking-tight">
              {title}
            </h2>
            {description ? (
              <p className="max-w-prose text-sm text-muted-foreground">
                {description}
              </p>
            ) : null}
          </div>
          {actions ? (
            <div className="flex flex-wrap items-center gap-2">{actions}</div>
          ) : null}
        </div>
        <CardContent className={cn("flex max-w-3xl flex-col gap-4", className)}>
          {children}
        </CardContent>
      </Card>
    </section>
  );
}

/**
 * Settings cards one under the other, and in two columns from `xl` up: each card stays whole, the
 * reading order runs down the first column, then the second.
 */
export function SettingsColumns({ children }: { children: ReactNode }) {
  return (
    <div className="flex flex-col gap-4 xl:block xl:columns-2 xl:gap-4 xl:*:mb-4 xl:*:last:mb-0">
      {children}
    </div>
  );
}
