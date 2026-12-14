import { ProgressBar } from "@/components/blocks/progress-bar";
import { TitledCard } from "@/components/blocks/titled-card";
import { PostingNotices } from "@/components/shared/jobs/posting/posting-notices";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useJob } from "@/features/jobs/api/use-job";
import { matchBand } from "@/features/jobs/helpers/match-bands";

import type { Card } from "@/features/opportunities/api/opportunities-api";
import {
  WHY_IT_FITS,
  reasonLine,
} from "@/features/opportunities/helpers/deck/card-text";

/** The assistant's strengths and gaps shown beside the deck; the posting's page has them all. */
const MAX_POINTS = 3;

/**
 * Beside the deck on a wide screen, under Like on a phone: why the posting on top fits. Its blend
 * first when it is rated (jobs J49), its keyword fit and what it matches, then the career and the
 * culture of the assistant's reading
 * (read from the posting, as More reads it) with their strengths and gaps, then what to know
 * before applying in full. A posting with no reading says so; a reading that could not be
 * loaded says so, with Retry.
 */
export function WhyItFits({ card }: { card: Card }) {
  const job = useJob(card.id);
  const detail = job.data;
  const career = detail?.match_career ?? null;
  const culture = detail?.match_culture ?? null;
  const read = career !== null && culture !== null;
  const blend = card.blend ?? detail?.blend ?? null;
  const reason = reasonLine(card);
  return (
    <TitledCard title={WHY_IT_FITS.title} description={WHY_IT_FITS.description}>
      <div data-testid="why-it-fits" className="flex flex-col gap-5">
        {blend !== null ? (
          <ProgressBar
            label={WHY_IT_FITS.blend}
            detail={WHY_IT_FITS.blendDetail}
            value={blend}
          />
        ) : null}
        <ProgressBar
          label={WHY_IT_FITS.fit}
          detail={WHY_IT_FITS.fitDetail}
          value={card.fit ?? 0}
          valueText={card.fit === null ? WHY_IT_FITS.none : String(card.fit)}
        />
        {reason ? (
          <p className="-mt-2 text-sm text-muted-foreground">{reason}</p>
        ) : null}
        {detail && read ? (
          <>
            <ProgressBar
              label={WHY_IT_FITS.career}
              detail={matchBand(career)}
              value={career}
            />
            <ProgressBar
              label={WHY_IT_FITS.culture}
              detail={matchBand(culture)}
              value={culture}
            />
            {detail.match ? (
              <div className="grid gap-4">
                <Points
                  title={WHY_IT_FITS.strengths}
                  lines={detail.match.strengths}
                />
                <Points title={WHY_IT_FITS.gaps} lines={detail.match.gaps} />
                {detail.match.current ? null : (
                  <p className="text-[13px] text-muted-foreground">
                    {WHY_IT_FITS.changed}
                  </p>
                )}
              </div>
            ) : null}
          </>
        ) : detail ? (
          <p className="text-sm text-muted-foreground">{WHY_IT_FITS.notRead}</p>
        ) : job.isError ? (
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <p role="alert" className="text-muted-foreground">
              {WHY_IT_FITS.failed}
            </p>
            <Button
              variant="outline"
              size="sm"
              onClick={() => void job.refetch()}
            >
              Retry
            </Button>
          </div>
        ) : (
          <div role="status" className="flex flex-col gap-3">
            <span className="sr-only">{WHY_IT_FITS.loading}</span>
            <Skeleton aria-hidden="true" className="h-12 w-full" />
            <Skeleton aria-hidden="true" className="h-12 w-full" />
          </div>
        )}
        {card.notices && card.notices.length > 0 ? (
          <div className="flex flex-col gap-2 border-t pt-4">
            <h3 className="text-[15px] font-semibold">
              {WHY_IT_FITS.beforeYouApply}
            </h3>
            <PostingNotices notices={card.notices} />
          </div>
        ) : null}
      </div>
    </TitledCard>
  );
}

function Points({ title, lines }: { title: string; lines: string[] }) {
  if (lines.length === 0) return null;
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <h3 className="text-[15px] font-semibold">{title}</h3>
      <ul
        aria-label={title}
        className="flex list-disc flex-col gap-1 pl-5 text-sm"
      >
        {lines.slice(0, MAX_POINTS).map((line, index) => (
          <li key={index} dir="auto" className="break-words">
            {line}
          </li>
        ))}
      </ul>
    </div>
  );
}
