import type { KeyboardEvent, MouseEvent } from "react";
import { Link } from "react-router";

import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Checkbox } from "@/components/ui/checkbox";
import { ApplyRow } from "@/features/jobs/components/apply-row";
import { cn } from "@/lib/utils";

import type { JobListItem } from "../../api/jobs-api";
import { formatDate } from "@/features/jobs/helpers/format";
import {
  initialOf,
  isNewPosting,
  placeLine,
} from "@/features/jobs/helpers/jobs-list";
import type { ListSelection } from "@/features/jobs/helpers/selection";
import {
  FitBadge,
  PayText,
  StatusBadge,
} from "@/components/shared/jobs/badges";
import { CriteriaBadge } from "@/components/shared/jobs/criteria-badge";
import { ListedMention } from "@/components/shared/jobs/listed-mention";
import { LivenessBadge } from "@/components/shared/jobs/liveness-badge";
import { PostingChoices } from "@/components/shared/jobs/posting/posting-choices";
import { StatusPill } from "@/components/blocks/status-pill";

/** One posting of the list as a compact card, what decides first at the top: the title, the
 * company and the place beside the score shown first (the blend when the posting is rated, then
 * its keyword fit; else the fit); then New, the status, may be closed, what is
 * outside the criteria of its search (a language among them), whether it was seen only in a list;
 * the pay and the date found; and Like, Pass and Apply, acted on in place. */
export function PostingItem({
  job,
  index,
  total,
  top,
  measure,
  focusable,
  isCurrent,
  from,
  selection,
  onKeyDown,
  onFocus,
  onClick,
  onApply,
}: {
  job: JobListItem;
  index: number;
  total: number;
  top: number;
  measure: (element: Element | null) => void;
  focusable: boolean;
  isCurrent: boolean;
  from: string;
  selection?: ListSelection;
  onKeyDown: (event: KeyboardEvent<HTMLLIElement>) => void;
  onFocus: () => void;
  onClick: (event: MouseEvent<HTMLLIElement>) => void;
  onApply: (id: string) => void;
}) {
  const checked = selection?.selected.has(job.id) ?? false;
  return (
    <li
      ref={measure}
      data-index={index}
      aria-posinset={index + 1}
      aria-setsize={total}
      aria-current={isCurrent ? "true" : undefined}
      tabIndex={focusable ? 0 : -1}
      onKeyDown={onKeyDown}
      onFocus={onFocus}
      onClick={onClick}
      className={cn(
        "absolute inset-x-2 top-0 flex cursor-pointer items-start gap-3 rounded-xl border border-transparent p-3.5 outline-none transition-colors hover:bg-muted focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:ring-inset",
        isCurrent &&
          "bg-muted before:absolute before:inset-y-3 before:left-0 before:w-[3px] before:rounded-full before:bg-primary",
        checked && "bg-highlight/40 hover:bg-highlight/60",
      )}
      style={{ transform: `translateY(${top}px)` }}
    >
      {selection ? (
        <Checkbox
          checked={checked}
          aria-label={`Select ${job.title} at ${job.company}`}
          tabIndex={-1}
          className="mt-2.5 cursor-pointer bg-card"
          onClick={(event) => {
            event.stopPropagation();
            selection.toggle(index, event.shiftKey);
          }}
        />
      ) : null}
      <div className="flex min-w-0 flex-1 flex-col gap-1.5">
        <div className="flex items-start gap-3">
          <Avatar size="lg" aria-hidden="true">
            <AvatarFallback className="bg-secondary font-medium text-secondary-foreground">
              {initialOf(job.company)}
            </AvatarFallback>
          </Avatar>
          <div className="flex min-w-0 flex-1 flex-col gap-0.5">
            {isCurrent ? (
              // Open beside the list: its pane's Open full page leads to its page.
              <span className="line-clamp-2 text-[15px] font-semibold break-words">
                {job.title}
              </span>
            ) : (
              <Link
                to={`/jobs/${job.id}`}
                state={{ from }}
                tabIndex={-1}
                className="line-clamp-2 text-[15px] font-semibold break-words hover:underline"
              >
                {job.title}
              </Link>
            )}
            <p className="truncate text-sm">{job.company}</p>
            <p className="truncate text-xs text-muted-foreground">
              {placeLine(job)}
            </p>
          </div>
          <div className="flex shrink-0 flex-col items-end gap-1">
            {/* A badge's tint is see-through: on white it reads at 4.5:1 even on a tinted item. */}
            <span className="inline-flex rounded-full bg-card">
              {job.blend === null ? (
                <FitBadge fit={job.fit} overridden={job.fit_overridden} />
              ) : (
                <FitBadge fit={job.blend} label="Blend" />
              )}
            </span>
            <SecondaryFit job={job} />
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {isNewPosting(job, new Date()) ? (
            <StatusPill tone="accent">New</StatusPill>
          ) : null}
          <span className="inline-flex rounded-full bg-card">
            <StatusBadge status={job.status} />
          </span>
          <LivenessBadge liveness={job.liveness} status={job.status} />
          <CriteriaBadge job={job} />
        </div>
        <ListedMention job={job} focusable={focusable} />
        <p className="flex items-baseline justify-between gap-2 text-xs">
          <PayText job={job} className="font-medium" />
          <time
            dateTime={job.found_on}
            className="shrink-0 text-muted-foreground tabular-nums"
          >
            {formatDate(job.found_on)}
          </time>
        </p>
        <div className="flex flex-wrap items-center justify-end gap-1.5">
          <PostingChoices job={job} compact focusable={focusable} />
          <ApplyRow job={job} focusable={focusable} onApply={onApply} />
        </div>
      </div>
    </li>
  );
}

/** Under the blend, the keyword fit it weighs: a secondary detail, when there is a blend. */
function SecondaryFit({ job }: { job: JobListItem }) {
  if (job.blend === null || job.fit === null) return null;
  return (
    <StatusPill className="tabular-nums">
      Fit {job.fit}
      {job.fit_overridden ? " manual" : null}
      <span className="sr-only">
        {" "}
        out of 100, your profile&apos;s words in the posting
        {job.fit_overridden ? ", set by hand" : ""}
      </span>
    </StatusPill>
  );
}
