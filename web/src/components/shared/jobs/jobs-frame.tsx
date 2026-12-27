import type { ReactNode } from "react";

import { Page, PageBody } from "@/components/blocks/page";
import { PageHeader } from "@/components/blocks/page-header";
import { PageTabs } from "@/components/blocks/page-tabs";
import { FinishSetupCard } from "@/components/shared/onboarding/onboarding-gate";

/** What the Jobs area is for, in one line under its title. */
const PURPOSE =
  "The postings found for you: see which deserve your time, and act on them here.";

/**
 * The Jobs area around both of its views: one header (the h1 "Jobs", what the area is for, the view's count, the
 * area's actions), the List and Map tabs, each carrying the current filter query so switching
 * keeps them, then the open view under the setup reminder.
 */
export function JobsFrame({
  query,
  description,
  actions,
  fill = false,
  children,
}: {
  /** The canonical filter query of the view, without `?`. */
  query: string;
  description: ReactNode;
  actions: ReactNode;
  /** The view takes the height the panel leaves (the List's panes, the Map), instead of its own. */
  fill?: boolean;
  children: ReactNode;
}) {
  const suffix = query ? `?${query}` : "";
  return (
    <Page fill={fill}>
      <PageHeader
        title="Jobs"
        description={
          <>
            <span className="block">{PURPOSE}</span>
            {description}
          </>
        }
        actions={actions}
      />
      <PageTabs
        fill={fill}
        label="Jobs views"
        tabs={[
          { to: `/jobs${suffix}`, label: "List" },
          { to: `/jobs/map${suffix}`, label: "Map" },
        ]}
      >
        <PageBody fill={fill} className="gap-4">
          <FinishSetupCard />
          {children}
        </PageBody>
      </PageTabs>
    </Page>
  );
}
