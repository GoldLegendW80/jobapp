/**
 * Apply on a row of the Jobs list (owner, 2026-11-05: "Apply also appears on Jobs list rows"),
 * offered under the posting page's conditions (no application under way, LinkedIn allowed, the
 * apply settings read) with the same reasons in a Tooltip while it waits. A misclick is easier on
 * a list, so the click opens a confirmation first (owner, 2026-11-06: "yes confirmation"): the
 * list's one dialog of Apply to a selection (`BulkApplyDialog`, opened by `onApply` with this
 * posting alone), which names the posting, its documents ready or written first, and what the
 * review box makes it do; its "Apply to 1" starts it as one Apply click. A row with an
 * application under way links to it instead.
 */
import { Link } from "react-router";

import { Button } from "@/components/ui/button";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import type { JobListItem } from "@/features/jobs/api/jobs-api";

import { applyDoesFromList } from "@/features/apply/helpers/apply-offer";
import type { Phase } from "@/features/apply/helpers/apply-state";
import { useApplyOffer } from "@/features/apply/hooks/use-apply-offer";

/** What a row says once an application is under way, by its phase. */
const UNDER_WAY: Partial<Record<Phase, string>> = {
  waiting: "Applying",
  filling: "Applying",
  submitting: "Applying",
  needs: "Waiting for you",
  review: "Waiting for you",
  unknown: "Check it",
  refused: "Check it",
  submitted: "Sent",
};

export function ApplyRow({
  job,
  from,
  focusable,
  onApply,
}: {
  job: JobListItem;
  /** The list's query string, so the posting page can come back to the same view. */
  from: string;
  /** The row has the list's focus: its button is the next tab stop. */
  focusable: boolean;
  /** Opens the list's confirmation for this posting. */
  onApply: (postingId: string) => void;
}) {
  const offer = useApplyOffer(job);
  if (offer.kind === "under-way") {
    const words = UNDER_WAY[offer.phase];
    return words ? (
      <Link
        to={`/jobs/${job.id}`}
        state={{ from }}
        tabIndex={focusable ? 0 : -1}
        className="text-xs font-medium underline underline-offset-4"
      >
        {words}
        <span className="sr-only">
          : the application to {job.title} at {job.company}
        </span>
      </Link>
    ) : null;
  }
  if (offer.kind === "hidden") return null;
  const { waits, settings } = offer;
  const disabled = waits !== null;
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        {/* A disabled button gets no pointer events: the span carries the Tooltip. */}
        <span tabIndex={disabled && focusable ? 0 : -1} className="inline-flex">
          <Button
            type="button"
            size="sm"
            variant="outline"
            className="h-7 px-2.5 text-xs"
            disabled={disabled}
            tabIndex={focusable ? 0 : -1}
            aria-label={`Apply to ${job.title} at ${job.company}`}
            aria-haspopup="dialog"
            onClick={() => {
              onApply(job.id);
            }}
          >
            Apply
          </Button>
        </span>
      </TooltipTrigger>
      <TooltipContent className="max-w-xs motion-reduce:animate-none!">
        {waits ?? (settings ? applyDoesFromList(settings) : "")}
      </TooltipContent>
    </Tooltip>
  );
}
