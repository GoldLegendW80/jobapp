/**
 * /activity and /activity/:workflow, "Activity": the person's workflow runs, what runs now at the
 * top (the Activity tab's count names them, so the two agree), then what needs a look (failed,
 * done with a problem), then what ended, each run opening its run page. The workflows sit in the
 * side rail as a filter. Outside production a "Test run" section starts a test agent, as before.
 */
import { Bot, Info } from "lucide-react";
import { useParams } from "react-router";

import { EmptyState } from "@/components/blocks/empty-state";
import { LoadError } from "@/components/blocks/load-error";
import { FitArea, FitColumn } from "@/components/blocks/fit-area";
import { Page } from "@/components/blocks/page";
import { PageHeader } from "@/components/blocks/page-header";
import { useTitle } from "@/hooks/use-title";
import { WORDING } from "@/lib/wording";

import { ACTIVE_FLOW_STATUSES } from "../api/activity-api";
import {
  useActivityCount,
  useWorkflowRuns,
  useWorkflows,
} from "../api/use-activity";
import { useAgents } from "../api/use-runs";
import { RunFigures, RunGroups } from "../components/run-groups";
import { RunningNow } from "../components/running-now";
import { TestRunCard } from "../components/test-run-card";
import { WorkflowNav } from "../components/workflow-nav";
import { WorkflowRunListLoading } from "../components/workflow-run-list";
import { useNow } from "../hooks/use-now";

export function ActivityPage() {
  const { workflow: key = null } = useParams();
  const workflows = useWorkflows();
  const runs = useWorkflowRuns(key);
  const count = useActivityCount();
  const agents = useAgents();
  const testAgents = (agents.data ?? []).filter((a) => a.test_only);
  const running = count.data
    ? (count.data.runs ?? []).filter((run) => !key || run.workflow === key)
    : null;
  const now = useNow(
    Boolean(running?.length) ||
      (runs.data?.some((run) => ACTIVE_FLOW_STATUSES.has(run.status)) ?? false),
  );
  const workflow = workflows.data?.find((one) => one.key === key);
  const title = workflow?.title ?? WORDING.allWorkflows;
  useTitle(key ? `${title}, ${WORDING.activity}` : WORDING.activity);
  const shown = new Set(running?.map((run) => run.id));
  // A run Running now shows is not listed again below it.
  const rest = runs.data?.filter((run) => !shown.has(run.id)) ?? [];
  const listed = rest.length ? rest : null;
  return (
    <Page fill>
      <PageHeader
        title={WORDING.activity}
        description={
          key
            ? `${title}${workflow?.sentence ? `: ${workflow.sentence}` : ""}`
            : "What the assistant and the app do for you: what runs now first, then what needs a look, then what ended."
        }
      />
      {runs.data?.length ? (
        <RunFigures runs={runs.data} underWay={running?.length} />
      ) : null}
      <FitArea className="lg:grid lg:grid-cols-[minmax(0,1fr)_18rem] lg:grid-rows-[minmax(0,1fr)] lg:gap-x-5">
        {/* The side rail scrolls as one on a wide screen; on a narrow one its parts flow around the runs. */}
        <div className="contents lg:relative lg:col-start-2 lg:row-start-1 lg:flex lg:min-h-0 lg:flex-col lg:gap-4 lg:overflow-y-auto lg:*:shrink-0">
          <div className="order-1 flex min-w-0 flex-col lg:order-none">
            <WorkflowNav
              workflows={workflows.data ?? []}
              loading={workflows.isPending}
            />
          </div>
          <aside className="order-3 flex min-w-0 flex-col gap-4 lg:order-none">
            {runs.data?.length ? (
              <p className="flex max-w-prose gap-2 text-xs text-muted-foreground">
                <Info aria-hidden="true" className="mt-px size-3.5 shrink-0" />
                <span>
                  On a Claude subscription the amount of a run is an estimate at
                  API prices, not a bill: each run counts toward your
                  plan&apos;s usage limits, and what you pay is set by your
                  plan.
                </span>
              </p>
            ) : null}
            {testAgents.length && !key ? (
              <TestRunCard agents={testAgents} />
            ) : null}
          </aside>
        </div>
        <FitColumn className="order-2 gap-8 lg:order-none lg:col-start-1 lg:row-start-1">
          <RunningNow runs={running ?? []} now={now} />
          {runs.isPending ? (
            <WorkflowRunListLoading />
          ) : runs.isError ? (
            <LoadError query={runs}>
              The activity could not be loaded.
            </LoadError>
          ) : listed ? (
            <RunGroups runs={listed} now={now} showWorkflow={!key} />
          ) : running?.length ? null : (
            <EmptyState
              icon={Bot}
              title={key ? "No run of this workflow yet" : "No activity yet"}
              description="What the assistant and the app do for you appears here, run by run."
            />
          )}
        </FitColumn>
      </FitArea>
    </Page>
  );
}
