import { CircleCheck, CircleX, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";

import { LetAssistantButton } from "@/components/shared/apply/let-assistant-button";
import { LoadError } from "@/components/blocks/load-error";
import { StatusPill } from "@/components/blocks/status-pill";
import { TitledCard } from "@/components/blocks/titled-card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useWorkflowRuns } from "@/features/agents/api/use-activity";
import type { QueueItem } from "@/features/apply/api/queue-api";
import { useLetAssistant } from "@/features/apply/api/use-let-assistant";
import { useWallStop } from "@/features/apply/api/use-wall-stop";
import { useQueue } from "@/features/apply/api/use-queue";
import {
  LET_ASSISTANT_SENTENCE,
  offersAssistant,
} from "@/features/apply/helpers/let-assistant";
import { formatDateTime } from "@/lib/format";

import {
  answerWord,
  failedRuns,
  needsPerson,
  stateWords,
} from "../helpers/overview";

/** How many rows of each kind the card shows; the rest are a link away. */
const ROWS = 4;

/**
 * What needs the person now, first on the Overview: the applications waiting for their answer, a
 * review or a sign in, each with the button that leads to it on the posting's page, then the
 * workflow runs that failed lately, each with a link to why. `now` is the page's clock.
 */
export function NeedsYouCard({ now }: { now: number }) {
  const queue = useQueue();
  const runs = useWorkflowRuns(null);
  const waiting = (queue.data?.items ?? []).filter(needsPerson);
  const failed = failedRuns(runs.data ?? [], now);
  const loading = queue.isPending || runs.isPending;
  const calm =
    queue.isSuccess && runs.isSuccess && !waiting.length && !failed.length;
  return (
    <TitledCard
      title="What needs you"
      description="Answer these first: nothing moves on them until you do."
      action={
        waiting.length > ROWS ? (
          <Button asChild variant="outline" className="h-11">
            <Link to="/applications">All {waiting.length} in Applications</Link>
          </Button>
        ) : null
      }
    >
      {queue.isError ? (
        <LoadError query={queue}>
          Your applications could not be read.
        </LoadError>
      ) : null}
      {runs.isError ? (
        <LoadError query={runs}>Your recent runs could not be read.</LoadError>
      ) : null}
      {loading ? <RowsLoading /> : null}
      {calm ? (
        <p className="flex items-center gap-2 text-[15px] text-muted-foreground">
          <CircleCheck aria-hidden="true" className="size-5 text-success" />
          Nothing needs you now. The app tells you here when something does.
        </p>
      ) : null}
      {waiting.length || failed.length ? (
        <div className="@container">
          <ul
            aria-label="What needs you"
            className="grid gap-x-10 @4xl:grid-cols-2"
          >
            {waiting.slice(0, ROWS).map((item) => (
              <WaitingRow key={item.id} item={item} />
            ))}
            {failed.slice(0, ROWS).map((run) => (
              <Row
                key={run.id}
                icon={CircleX}
                title={`${run.workflow_title} failed`}
                detail={[
                  run.subject?.words,
                  formatDateTime(run.finished_at ?? run.created_at),
                ]
                  .filter(Boolean)
                  .join(", ")}
                pill={<StatusPill tone="danger">Failed</StatusPill>}
                action={
                  <Button asChild variant="outline" className="h-11">
                    <Link to={`/activity/runs/${run.id}`}>
                      See why{" "}
                      <span className="sr-only">
                        {run.workflow_title} failed
                      </span>
                    </Link>
                  </Button>
                }
              />
            ))}
            {failed.length > ROWS ? (
              <li className="py-3 text-sm">
                <Link to="/activity" className="underline underline-offset-4">
                  {failed.length - ROWS} more failed runs in Activity
                </Link>
              </li>
            ) : null}
          </ul>
        </div>
      ) : null}
    </TitledCard>
  );
}

function WaitingRow({ item }: { item: QueueItem }) {
  const state = stateWords(item);
  const word = answerWord(item, useWallStop(item) !== null);
  const assistant = useLetAssistant();
  return (
    <Row
      title={item.title}
      detail={item.company}
      href={offersAssistant(item) ? `/jobs/${item.posting_id}` : undefined}
      note={offersAssistant(item) ? LET_ASSISTANT_SENTENCE : undefined}
      pill={<StatusPill tone={state.tone}>{state.label}</StatusPill>}
      action={
        offersAssistant(item) ? (
          <LetAssistantButton
            busy={assistant.isPending}
            className="h-11"
            full={false}
            subject={`${item.title} at ${item.company}`}
            onClick={() => {
              assistant.mutate(item);
            }}
          />
        ) : (
          <Button asChild className="h-11">
            <Link to={`/jobs/${item.posting_id}`}>
              {word}
              <span className="sr-only">
                : {item.title} at {item.company}
              </span>
            </Link>
          </Button>
        )
      }
    />
  );
}

function Row({
  icon: Icon,
  title,
  detail,
  href,
  note,
  pill,
  action,
}: {
  icon?: LucideIcon;
  title: string;
  detail: string;
  /** The posting, when the action is no link to it. */
  href?: string;
  /** A sentence under the detail, wrapped, not cut. */
  note?: string;
  pill: ReactNode;
  action: ReactNode;
}) {
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b py-3 first:pt-0 last:border-b-0 last:pb-0 @4xl:nth-last-2:border-b-0 @4xl:nth-last-2:pb-0 @4xl:nth-[2]:pt-0">
      {Icon ? (
        <Icon aria-hidden="true" className="size-5 shrink-0 text-destructive" />
      ) : null}
      <div className="flex min-w-0 flex-1 basis-48 flex-col">
        {href ? (
          <Link
            to={href}
            className="truncate text-[15px] font-semibold underline-offset-4 hover:underline"
          >
            {title}
          </Link>
        ) : (
          <span className="truncate text-[15px] font-semibold">{title}</span>
        )}
        <span className="truncate text-[13px] text-muted-foreground">
          {detail}
        </span>
        {note ? (
          <span className="mt-1 text-[13px] text-muted-foreground">{note}</span>
        ) : null}
      </div>
      {pill}
      {action}
    </li>
  );
}

function RowsLoading() {
  return (
    <div role="status" className="flex flex-col gap-3">
      <span className="sr-only">Loading what needs you</span>
      {[0, 1].map((row) => (
        <Skeleton key={row} aria-hidden="true" className="h-11 w-full" />
      ))}
    </div>
  );
}
