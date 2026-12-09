import { useState } from "react";
import { Link } from "react-router";

import { LoadError } from "@/components/blocks/load-error";
import { Section } from "@/components/blocks/section";
import { StatusPill } from "@/components/blocks/status-pill";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { useJob } from "@/features/jobs/api/use-job";
import { formatDate } from "@/lib/format";

import { RECENT_LIMIT, type Application } from "../api/apply-api";
import { statusLine } from "../helpers/apply-state";
import { useRecentApplications } from "../api/use-recent-applications";
import { endedAt, endedOf, endOf } from "../helpers/queue-groups";
import {
  inView,
  isRelaunchable,
  type EndedView,
} from "../helpers/relaunch-state";
import { GroupTitle } from "./group-title";

/** The page's selection of applications to relaunch (apply A40), owned by the page. */
export interface RelaunchSelection {
  selected: ReadonlySet<string>;
  /** The bound of one click is reached: no other box can be ticked. */
  full: boolean;
  onToggle: (id: string, on: boolean) => void;
  /** Select all of the quick view: the relaunchable ones it shows, in its order. */
  onSelectAll: (ids: readonly string[]) => void;
}

/** Each "Show more" adds this many rows; each row reads its posting's name. */
export const ENDED_STEP = 10;

/**
 * Ended, the last group of /applications: the person's newest applications that ended (sent,
 * cancelled, closed, failed), newest first, ten at a time, each with its end in a pill, the
 * sentence of what happened and its date; the posting's name leads to the posting. They come from
 * the person's newest applications (`GET /api/applications`, at most `RECENT_LIMIT`), less those
 * the queue (`queued`) still lists. A40: the quick view Failed (failed and blocked), a box on
 * each one that can be relaunched (failed, not sent, cancelled), and Select all of the view.
 */
export function EndedApplications({
  queued,
  selection,
}: {
  queued: readonly { id: string }[];
  selection?: RelaunchSelection;
}) {
  const query = useRecentApplications();
  const [shown, setShown] = useState(ENDED_STEP);
  const [view, setView] = useState<EndedView>("all");
  if (query.isPending) return null;
  if (query.data === undefined)
    return (
      <Section title="Ended">
        <LoadError query={query}>
          Your ended applications could not be loaded.
        </LoadError>
      </Section>
    );
  const all = endedOf(query.data, queued);
  if (all.length === 0) return null;
  const ended = all.filter((application) => inView(application, view));
  const failed = all.filter((application) => inView(application, "failed"));
  const rows = ended.slice(0, shown);
  const selectable = ended
    .filter((application) => isRelaunchable(application.state))
    .map((application) => application.id);
  return (
    <Section
      title={<GroupTitle label="Ended" count={all.length} />}
      description={
        query.data.length >= RECENT_LIMIT
          ? `Sent, cancelled or closed, among your newest ${RECENT_LIMIT} applications.`
          : "Sent, cancelled or closed. Open one to see its posting and its history."
      }
    >
      <div className="flex flex-wrap items-center gap-3">
        <ToggleGroup
          type="single"
          variant="outline"
          size="sm"
          aria-label="Show"
          value={view}
          onValueChange={(next) => {
            if (next === "all" || next === "failed") {
              setView(next);
              setShown(ENDED_STEP);
            }
          }}
        >
          <ToggleGroupItem value="all">All ({all.length})</ToggleGroupItem>
          <ToggleGroupItem value="failed">
            Failed ({failed.length})
          </ToggleGroupItem>
        </ToggleGroup>
        {selection && selectable.length > 0 ? (
          <Button
            variant="outline"
            size="sm"
            disabled={selectable.every((id) => selection.selected.has(id))}
            onClick={() => {
              selection.onSelectAll(selectable);
            }}
          >
            Select all ({selectable.length})
          </Button>
        ) : null}
      </div>
      {ended.length === 0 ? (
        <p className="text-sm text-muted-foreground">Nothing failed.</p>
      ) : (
        <Card className="gap-0 py-0">
          <ul aria-label="Ended applications" className="divide-y">
            {rows.map((application) => (
              <EndedRow
                key={application.id}
                application={application}
                selection={selection}
              />
            ))}
          </ul>
        </Card>
      )}
      {ended.length > shown ? (
        <Button
          variant="outline"
          className="w-full sm:w-fit"
          onClick={() => {
            setShown((now) => now + ENDED_STEP);
          }}
        >
          Show {Math.min(ENDED_STEP, ended.length - shown)} more
        </Button>
      ) : null}
    </Section>
  );
}

/** One ended application: the posting, its end, what happened and when; its box to relaunch. */
function EndedRow({
  application,
  selection,
}: {
  application: Application;
  selection?: RelaunchSelection;
}) {
  const job = useJob(application.posting_id);
  const end = endOf(application);
  const title = job.data
    ? job.data.title
    : job.isError
      ? "A posting no longer in your list"
      : "Reading the posting";
  return (
    <li className="flex flex-col gap-1.5 px-5 py-4 sm:flex-row sm:items-start sm:justify-between sm:gap-6">
      <div className="flex min-w-0 items-start gap-3">
        {selection && isRelaunchable(application.state) ? (
          <Checkbox
            className="mt-1"
            aria-label={`Select ${title} to relaunch`}
            checked={selection.selected.has(application.id)}
            disabled={selection.full && !selection.selected.has(application.id)}
            onCheckedChange={(on) => {
              selection.onToggle(application.id, on === true);
            }}
          />
        ) : null}
        <div className="flex min-w-0 flex-col gap-0.5">
          <Link
            to={`/jobs/${application.posting_id}`}
            className="w-fit font-semibold underline-offset-4 [overflow-wrap:anywhere] hover:underline"
          >
            {title}
          </Link>
          {job.data ? (
            <span className="text-sm text-muted-foreground">
              {job.data.company}
            </span>
          ) : null}
          <p className="text-sm">{statusLine(application)}</p>
        </div>
      </div>
      <div className="flex shrink-0 items-center gap-3 sm:flex-col sm:items-end sm:gap-1.5">
        {end ? <StatusPill tone={end.tone}>{end.text}</StatusPill> : null}
        <time
          dateTime={endedAt(application)}
          className="text-sm text-muted-foreground tabular-nums"
        >
          {formatDate(endedAt(application))}
        </time>
      </div>
    </li>
  );
}
