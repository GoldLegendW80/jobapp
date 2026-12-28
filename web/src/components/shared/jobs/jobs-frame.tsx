import type { ReactNode } from "react";

import { Page, PageBody } from "@/components/blocks/page";
import { PageHeader } from "@/components/blocks/page-header";
import { PageTabs } from "@/components/blocks/page-tabs";
import { FinishSetupCard } from "@/components/shared/onboarding/onboarding-gate";

/** What the Jobs area is for: said to a screen reader, the count stands in its place on screen. */
const PURPOSE =
  "The postings found for you: see which deserve your time, and act on them here.";

/**
 * The Jobs area around both of its views, its top compact (owner, 2026-12-28): one row for the h1
 * "Jobs", the view's count and the area's actions; one for the List and Map tabs, each carrying
 * the current filter query so switching keeps them, with the view's `toolbar` beside them; then
 * the open view: its `statuses` row, the setup reminder, and the rest.
 */
export function JobsFrame({
  query,
  description,
  actions,
  toolbar,
  statuses,
  fill = false,
  children,
}: {
  /** The canonical filter query of the view, without `?`. */
  query: string;
  description: ReactNode;
  actions: ReactNode;
  /** On the tabs' row: the search box and Filters. */
  toolbar?: ReactNode;
  /** The first row of the view: the status toggles and the active filters. */
  statuses?: ReactNode;
  /** The view takes the height the panel leaves (the List's panes, the Map), instead of its own. */
  fill?: boolean;
  children: ReactNode;
}) {
  const suffix = query ? `?${query}` : "";
  return (
    <Page fill={fill} compact>
      <PageHeader
        compact
        title="Jobs"
        description={
          <>
            <span className="sr-only">{PURPOSE} </span>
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
        beside={toolbar}
      >
        <PageBody fill={fill} className="gap-3">
          {statuses}
          <FinishSetupCard />
          {children}
        </PageBody>
      </PageTabs>
    </Page>
  );
}
