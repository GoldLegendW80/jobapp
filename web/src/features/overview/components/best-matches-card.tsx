import { Sparkles } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";

import { EmptyState } from "@/components/blocks/empty-state";
import { LoadError } from "@/components/blocks/load-error";
import { ProgressBar } from "@/components/blocks/progress-bar";
import { TitledCard } from "@/components/blocks/titled-card";
import {
  BulkApplyDialog,
  type BulkApplyRequest,
} from "@/components/shared/apply/bulk-apply";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useApplyOffer } from "@/features/apply/hooks/use-apply-offer";
import type { JobListItem } from "@/features/jobs/api/jobs-api";
import { useJobs } from "@/features/jobs/api/use-jobs";
import { listQuery } from "@/features/jobs/api/jobs-api";
import { shownScore } from "@/features/jobs/helpers/score";

import { bestByBlend, jobsLink, OPEN_FILTERS } from "../helpers/overview";

/**
 * The best matches to apply to: of the open postings that match best (the hundred the Jobs
 * list's first page holds, in its "Best match" order), those with the best blend of fit, career
 * and culture, then the unrated ones by their fit. Each opens its posting, or applies through
 * the Jobs list's own confirmation (`BulkApplyDialog`).
 */
export function BestMatchesCard() {
  const jobs = useJobs(listQuery(OPEN_FILTERS));
  const best = bestByBlend(jobs.data?.pages[0]?.items ?? []);
  const [applying, setApplying] = useState<BulkApplyRequest | null>(null);
  return (
    <TitledCard
      title="Best matches"
      description="Ranked by blend of fit, career and culture, among your 100 best matched open postings."
      action={
        <Button asChild variant="outline" className="h-11">
          <Link to={jobsLink(OPEN_FILTERS)}>See all</Link>
        </Button>
      }
    >
      {jobs.isError ? (
        <LoadError query={jobs}>Your postings could not be read.</LoadError>
      ) : null}
      {jobs.isPending ? (
        <div role="status" className="flex flex-col gap-4">
          <span className="sr-only">Loading your best matches</span>
          {[0, 1, 2].map((row) => (
            <Skeleton key={row} aria-hidden="true" className="h-16 w-full" />
          ))}
        </div>
      ) : null}
      {jobs.isSuccess && !best.length ? (
        <EmptyState
          flat
          icon={Sparkles}
          title="No match to apply to yet"
          description="Postings show here once a search finds them and the app scores their fit."
          actions={
            <Button asChild className="h-11">
              <Link to="/jobs?find=1">Find jobs</Link>
            </Button>
          }
        />
      ) : null}
      {best.length ? (
        <ul
          aria-label="Best matches"
          className="@container flex flex-col gap-5"
        >
          {best.map((job) => {
            const shown = shownScore(job);
            return (
              <li
                key={job.id}
                className="flex flex-col gap-2.5 @lg:flex-row @lg:items-end @lg:gap-5"
              >
                <ProgressBar
                  className="min-w-0 flex-1"
                  label={job.title}
                  detail={[
                    job.company,
                    job.location,
                    job.fit === null ? null : `fit ${String(job.fit)}`,
                  ]
                    .filter(Boolean)
                    .join(", ")}
                  value={shown.value ?? 0}
                  valueText={
                    shown.value === null
                      ? "Not scored yet"
                      : `${shown.label} ${String(shown.value)}`
                  }
                />
                <div className="flex shrink-0 flex-wrap gap-2 @lg:max-w-60">
                  <Button asChild variant="outline" className="h-11">
                    <Link to={`/jobs/${job.id}`}>
                      Open{" "}
                      <span className="sr-only">
                        {job.title} at {job.company}
                      </span>
                    </Link>
                  </Button>
                  <MatchApply
                    job={job}
                    onApply={() => {
                      setApplying({ ids: [job.id], key: Date.now() });
                    }}
                  />
                </div>
              </li>
            );
          })}
        </ul>
      ) : null}
      <BulkApplyDialog
        request={applying}
        onClose={() => {
          setApplying(null);
        }}
        onApplied={() => undefined}
      />
    </TitledCard>
  );
}

/** Apply on a match, under the Jobs list's conditions (`useApplyOffer`). */
function MatchApply({
  job,
  onApply,
}: {
  job: JobListItem;
  onApply: () => void;
}) {
  const offer = useApplyOffer(job);
  if (offer.kind === "under-way") {
    return (
      <Button asChild variant="ghost" className="h-11">
        <Link to={`/jobs/${job.id}`}>
          Application under way
          <span className="sr-only">
            : {job.title} at {job.company}
          </span>
        </Link>
      </Button>
    );
  }
  if (offer.kind === "hidden") return null;
  const { waits } = offer;
  return (
    <>
      <Button
        type="button"
        className="h-11"
        disabled={waits !== null}
        aria-haspopup="dialog"
        aria-describedby={waits ? `${job.id}-waits` : undefined}
        aria-label={`Apply to ${job.title} at ${job.company}`}
        onClick={onApply}
      >
        Apply
      </Button>
      {waits ? (
        <p
          id={`${job.id}-waits`}
          className="basis-full text-[13px] text-muted-foreground"
        >
          {waits}
        </p>
      ) : null}
    </>
  );
}
