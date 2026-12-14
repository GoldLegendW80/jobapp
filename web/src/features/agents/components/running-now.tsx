import { Clock, Zap } from "lucide-react";
import { Link } from "react-router";

import { Section } from "@/components/blocks/section";
import { StatusPill } from "@/components/blocks/status-pill";
import { Card } from "@/components/ui/card";
import { formatDateTime } from "@/lib/format";

import type { WorkflowRun } from "../api/activity-api";
import { durationWords, secondsOf } from "../helpers/activity";
import { FlowStatusIcon } from "./flow-status-icon";

/**
 * Activity's Running now, at the top: every run of the person queued, running or waiting,
 * whatever started it, with what it does in plain words, its subject and trigger, since when
 * and for how long, each opening its run page. Nothing when none runs.
 */
export function RunningNow({
  runs,
  now,
}: {
  runs: WorkflowRun[];
  now: number;
}) {
  if (!runs.length) return null;
  return (
    <Section
      title={
        <span className="flex items-center gap-2">
          Running now{" "}
          <StatusPill tone="warning" className="tabular-nums">
            {runs.length}
          </StatusPill>
        </span>
      }
      description="Queued, running or waiting, whatever started it. This page follows them by itself."
    >
      <Card className="gap-0 overflow-hidden py-0">
        <ul aria-label="Runs running now" className="divide-y">
          {runs.map((run) => {
            const took = durationWords(secondsOf(run, now));
            return (
              <li key={run.id} data-status={run.status}>
                <Link
                  to={`/activity/runs/${encodeURIComponent(run.id)}`}
                  className="flex min-w-0 items-start gap-3 px-4 py-3 outline-none hover:bg-accent/60 focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:ring-inset"
                >
                  <FlowStatusIcon status={run.status} className="mt-0.5" />
                  <span className="flex min-w-0 flex-1 flex-col gap-1">
                    <span className="truncate text-sm font-medium">
                      {run.doing ?? run.workflow_title}
                    </span>
                    <span className="text-xs text-muted-foreground">
                      {run.subject ? (
                        <>
                          <span className="font-medium text-foreground/80">
                            {run.subject.words}
                          </span>
                          {". "}
                        </>
                      ) : null}
                      {run.trigger.words}
                    </span>
                  </span>
                  <span className="flex shrink-0 flex-col items-end gap-1 text-xs text-muted-foreground tabular-nums">
                    <span className="flex items-center gap-1">
                      <Zap aria-hidden="true" className="size-3" />
                      Since {formatDateTime(run.created_at)}
                    </span>
                    {took ? (
                      <span className="flex items-center gap-1">
                        <Clock aria-hidden="true" className="size-3" />
                        <span className="sr-only">For </span>
                        {took}
                      </span>
                    ) : null}
                  </span>
                </Link>
              </li>
            );
          })}
        </ul>
      </Card>
    </Section>
  );
}
