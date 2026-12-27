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
import { STICKY_HEADERS } from "@/components/blocks/fit-area";
import { Page, PageBody } from "@/components/blocks/page";
import { PageHeader } from "@/components/blocks/page-header";
import { useTitle } from "@/hooks/use-title";
import { cn } from "@/lib/utils";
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
      <PageBody
        fill
        // Children unshrunk, so a clipping card keeps its height in the scrolling column.
        className={cn("gap-8 *:shrink-0", STICKY_HEADERS)}
        lead={
          <WorkflowNav
            workflows={workflows.data ?? []}
            loading={workflows.isPending}
          />
        }
        aside={
          runs.data?.length || (testAgents.length && !key) ? (
            <>
              {runs.data?.length ? (
                <p className="flex max-w-prose gap-2 text-xs text-muted-foreground">
                  <Info
                    aria-hidden="true"
                    className="mt-px size-3.5 shrink-0"
                  />
                  <span>
                    On a Claude subscription the amount of a run is an estimate
                    at API prices, not a bill: each run counts toward your
                    plan&apos;s usage limits, and what you pay is set by your
                    plan.
                  </span>
                </p>
              ) : null}
              {testAgents.length && !key ? (
                <TestRunCard agents={testAgents} />
              ) : null}
            </>
          ) : null
        }
      >
        <RunningNow runs={running ?? []} now={now} />
        {runs.isPending ? (
          <WorkflowRunListLoading />
        ) : runs.isError ? (
          <LoadError query={runs}>The activity could not be loaded.</LoadError>
        ) : listed ? (
          <RunGroups runs={listed} now={now} showWorkflow={!key} />
        ) : running?.length ? null : (
          <EmptyState
            icon={Bot}
            title={key ? "No run of this workflow yet" : "No activity yet"}
            description="What the assistant and the app do for you appears here, run by run."
          />
        )}
      </PageBody>
    </Page>
  );
}
