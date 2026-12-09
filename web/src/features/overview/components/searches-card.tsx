import { SearchX } from "lucide-react";
import { Link } from "react-router";

import { BarChart } from "@/components/blocks/bar-chart";
import { EmptyState } from "@/components/blocks/empty-state";
import { LoadError } from "@/components/blocks/load-error";
import { TitledCard } from "@/components/blocks/titled-card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useSweeps } from "@/features/jobs/api/use-sweeps";

import { peak, SEARCH_BARS, searchBars } from "../helpers/overview";

/**
 * The postings each of the last searches found, and of which new, as bars; the figures of the one
 * that found most show at once, its tooltip above the tallest bar. Its action opens the postings
 * the newest search added.
 */
export function SearchesCard() {
  const sweeps = useSweeps();
  const bars = searchBars(sweeps.data?.items ?? []);
  const newest = bars.at(-1);
  return (
    <TitledCard
      title="Postings found per search"
      description={`Your last ${String(SEARCH_BARS)} searches: what each found, and of which new.`}
      action={
        newest ? (
          <Button asChild variant="outline" className="h-11">
            <Link to={`/jobs?sweep=${encodeURIComponent(newest.id)}`}>
              See the newest
            </Link>
          </Button>
        ) : null
      }
    >
      {sweeps.isError ? (
        <LoadError query={sweeps}>Your searches could not be read.</LoadError>
      ) : null}
      {sweeps.isPending ? (
        <div role="status">
          <span className="sr-only">Loading your searches</span>
          <Skeleton aria-hidden="true" className="h-64 w-full" />
        </div>
      ) : null}
      {sweeps.isSuccess && !bars.length ? (
        <EmptyState
          flat
          icon={SearchX}
          title="No search has run yet"
          description="A search reads the job websites you tick and keeps the postings that fit."
          actions={
            <Button asChild className="h-11">
              <Link to="/jobs?find=1">Find jobs</Link>
            </Button>
          }
        />
      ) : null}
      {bars.length ? (
        <BarChart
          label="Postings found per search"
          bars={bars}
          valueName="Found"
          partName="Of which new"
          highlight={peak(bars)}
        />
      ) : null}
    </TitledCard>
  );
}
