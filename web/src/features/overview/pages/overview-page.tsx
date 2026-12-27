import { useState } from "react";

import { Page, PageBody } from "@/components/blocks/page";
import { PageHeader } from "@/components/blocks/page-header";
import { FinishSetupCard } from "@/components/shared/onboarding/onboarding-gate";
import { useMe } from "@/features/auth/api/use-me";
import { useTitle } from "@/hooks/use-title";

import { BestMatchesCard } from "../components/best-matches-card";
import { KeyFigures } from "../components/key-figures";
import { NeedsYouCard } from "../components/needs-you-card";
import { NextSearchCard } from "../components/next-search-card";
import { SearchesCard } from "../components/searches-card";
import { UnderWayCard } from "../components/under-way-card";

/**
 * /overview, the signed in home (#931, UI2): what needs the person first (with Finish setting up
 * while the wizard is put off), then the key figures, and under them, the searches and the best
 * matches, in a column beside the scheduled searches and the applications under way, the two
 * columns scrolling each on their own so the page fits the screen. Each card has its own loading, empty and error states and its one action.
 */
export function OverviewPage() {
  useTitle("Overview");
  const me = useMe();
  // Today, as the page opened: the figures' "today" and the failed runs' window read it.
  const [now] = useState(() => new Date());
  const first = me.data?.name.trim().split(/\s+/)[0];
  return (
    <Page fill>
      <PageHeader
        title={first ? `Welcome back, ${first}` : "Welcome back"}
        description="Your search at a glance: what needs you first, then how it goes."
      />
      <FinishSetupCard />
      <PageBody
        fill
        aside={
          <>
            <NextSearchCard />
            <UnderWayCard />
          </>
        }
      >
        <NeedsYouCard now={now.getTime()} />
        <KeyFigures now={now} />
        <SearchesCard />
        <BestMatchesCard />
      </PageBody>
    </Page>
  );
}
