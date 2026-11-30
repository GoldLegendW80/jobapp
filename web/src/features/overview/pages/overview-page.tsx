import { LayoutGrid } from "lucide-react";
import { Link } from "react-router";

import { EmptyState } from "@/components/blocks/empty-state";
import { Page } from "@/components/blocks/page";
import { PageHeader } from "@/components/blocks/page-header";
import { Button } from "@/components/ui/button";
import { useTitle } from "@/hooks/use-title";

/** /overview, a placeholder until the Overview page is built (#931): it says what it will hold. */
export function OverviewPage() {
  useTitle("Overview");
  return (
    <Page>
      <PageHeader
        title="Overview"
        description="Your whole search on one page."
      />
      <EmptyState
        icon={LayoutGrid}
        title="Coming soon"
        description="This page will show what needs you, your key figures, your searches and the next one, your best matches and the applications under way, each with its action. Until then, Jobs is your home."
        actions={
          <Button asChild>
            <Link to="/jobs">Open Jobs</Link>
          </Button>
        }
      />
    </Page>
  );
}
