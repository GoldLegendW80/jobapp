import { TitledCard } from "@/components/blocks/titled-card";

import type { JobDetail } from "@/features/jobs/api/jobs-api";
import { matchBand } from "@/features/jobs/helpers/match-bands";

/**
 * "Why it fits": the figures that say whether the posting is worth the person's time, large and in
 * one row: the blend of the fit with career and culture first (jobs J49), the keyword fit, and the assistant's
 * career and culture scores with their band. A figure not computed yet says so in words. The
 * strengths and gaps of the reading stay in "Career and culture" further down.
 */
export function PostingFitSummary({ job }: { job: JobDetail }) {
  const match = job.match ?? null;
  return (
    <TitledCard
      title="Why it fits"
      description="The blend weighs the three together: your keyword fit counts your profile's words, career and culture are the assistant's reading of the posting."
    >
      <dl className="grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-4">
        <Figure label="Blend" value={job.blend} none="Not read yet" />
        <Figure
          label="Keyword fit"
          value={job.fit}
          words={job.fit_overridden ? "Set by hand" : undefined}
          none="Not scored yet"
        />
        <Figure
          label="Career"
          value={match?.career ?? null}
          words={match ? matchBand(match.career) : undefined}
          none="Not read yet"
        />
        <Figure
          label="Culture"
          value={match?.culture ?? null}
          words={match ? matchBand(match.culture) : undefined}
          none="Not read yet"
        />
      </dl>
    </TitledCard>
  );
}

function Figure({
  label,
  value,
  words,
  none,
}: {
  label: string;
  value: number | null;
  words?: string;
  none: string;
}) {
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="flex flex-col">
        {value === null ? (
          <span className="text-[15px] text-muted-foreground">{none}</span>
        ) : (
          <>
            <span className="text-[1.75rem] leading-tight font-semibold tracking-tight tabular-nums">
              {value}
              <span className="sr-only"> out of 100</span>
            </span>
            {words ? (
              <span className="text-[13px] text-muted-foreground">{words}</span>
            ) : null}
          </>
        )}
      </dd>
    </div>
  );
}
