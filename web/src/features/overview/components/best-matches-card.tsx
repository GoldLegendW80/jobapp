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
import type { Application } from "@/features/apply/api/apply-api";
import { useApplySettings } from "@/features/apply/api/use-apply-settings";
import { useRecentApplications } from "@/features/apply/api/use-recent-applications";
import { applyWaits, linkedInOf } from "@/features/apply/helpers/apply-offer";
import { phaseOf } from "@/features/apply/helpers/apply-state";
import { useLinkedIn } from "@/features/browser/api/use-linkedin";
import type { JobListItem } from "@/features/jobs/api/jobs-api";
import { useJobs } from "@/features/jobs/api/use-jobs";
import { listQuery } from "@/features/jobs/api/jobs-api";
import { isListed, LISTED_WAITS } from "@/features/jobs/helpers/listed-words";

import { bestByBlend, jobsLink, OPEN_FILTERS } from "../helpers/overview";

/**
 * The best matches to apply to: of the open postings with the best fit (the hundred the Jobs
 * list's first page holds), those with the best blend of fit, career and culture. Each opens its
 * posting, or applies through the Jobs list's own confirmation (`BulkApplyDialog`).
 */
export function BestMatchesCard() {
  const jobs = useJobs(listQuery(OPEN_FILTERS));
  const best = bestByBlend(jobs.data?.pages[0]?.items ?? []);
  const [applying, setApplying] = useState<BulkApplyRequest | null>(null);
  return (
    <TitledCard
      title="Best matches"
      description="Ranked by blend of fit, career and culture, among the 100 open postings with the best fit."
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
          {best.map((job) => (
            <li
              key={job.id}
              className="flex flex-col gap-2.5 @lg:flex-row @lg:items-end @lg:gap-5"
            >
              <ProgressBar
                className="min-w-0 flex-1"
                label={job.title}
                detail={[job.company, job.location, `fit ${String(job.fit)}`]
                  .filter(Boolean)
                  .join(", ")}
                value={job.blend ?? job.fit ?? 0}
                valueText={job.blend === null ? "No blend" : String(job.blend)}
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
          ))}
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

/** The newest application of the posting, from the person's newest ones. */
const latestOf = (items: readonly Application[], postingId: string) =>
  items.find((item) => item.posting_id === postingId) ?? null;

/**
 * Apply on a match, under the Jobs list's conditions: no application under way (then where it
 * stands, as a link), LinkedIn allowed, the apply settings read, the posting's own page read.
 */
function MatchApply({
  job,
  onApply,
}: {
  job: JobListItem;
  onApply: () => void;
}) {
  const recent = useRecentApplications();
  const settings = useApplySettings();
  const { onLinkedIn } = linkedInOf(job.url);
  const linkedin = useLinkedIn({ enabled: onLinkedIn });
  const latest = recent.data ? latestOf(recent.data, job.id) : null;
  if (recent.data && phaseOf(latest) !== "idle") {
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
  if (onLinkedIn && !linkedin.data?.allowed) return null;
  const waits = isListed(job)
    ? LISTED_WAITS
    : recent.data
      ? applyWaits(settings)
      : recent.isError
        ? "Your applications could not be read. Open the posting to apply."
        : "Reading your applications";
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
