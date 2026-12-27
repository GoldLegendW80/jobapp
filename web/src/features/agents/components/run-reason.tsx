import { Link } from "react-router";

import { TitledCard } from "@/components/blocks/titled-card";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

import type { WorkflowRunDetail } from "../api/activity-api";

const TITLES: Partial<Record<WorkflowRunDetail["status"], string>> = {
  failure: "Why it failed",
  partial: "What went wrong",
  skipped: "Why it had nothing to do",
  cancelled: "Why it stopped",
};

/**
 * First on a run's page when the run says why it ended so: the reason in its words, and the
 * posting it was about, to act on from there.
 */
export function RunReason({ run }: { run: WorkflowRunDetail }) {
  if (!run.reason) return null;
  const problem = run.status === "failure" || run.status === "partial";
  return (
    <TitledCard
      title={TITLES[run.status] ?? "Why"}
      className={cn(
        problem &&
          (run.status === "failure"
            ? "border-destructive/50 bg-destructive/5"
            : "border-warning/60 bg-warning/5"),
      )}
      action={
        run.subject?.job_id ? (
          <Button asChild variant={problem ? "default" : "outline"}>
            <Link to={`/jobs/${encodeURIComponent(run.subject.job_id)}`}>
              Open the posting
            </Link>
          </Button>
        ) : null
      }
    >
      {/* Clamped on a wide screen, where the run's page fits the window: a long reason scrolls here. */}
      <p
        className="max-w-prose text-[15px] lg:max-h-[20dvh] lg:overflow-y-auto"
        data-testid="run-reason"
      >
        {run.reason}
      </p>
    </TitledCard>
  );
}
