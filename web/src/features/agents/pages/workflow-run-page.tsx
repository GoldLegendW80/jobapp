/**
 * /activity/runs/:id: one workflow run, as a GitHub Actions run page. Its status by the title,
 * why it failed or ended with a problem first, then on the side its summary (trigger, who,
 * status, total duration, tokens, cost) and its steps, and beside them two tabs: the log of the
 * agent step chosen (`?step=`), live, and the workflow's graph with each step's status and
 * duration. On a wide screen the page fits the window and each column scrolls on its own.
 * While the run goes on its statuses and durations are read again by themselves, and the steps
 * still to come show as waiting. `:id` may be an agent run's id (an old /runs/:id link): the
 * page then moves to its workflow run's address with that step open.
 */
import { SearchX } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";

import { EmptyState } from "@/components/blocks/empty-state";
import { LoadError } from "@/components/blocks/load-error";
import { FitArea, FitTabs } from "@/components/blocks/fit-area";
import { FitPanel } from "@/components/blocks/fit-panel";
import { LoadingCard } from "@/components/blocks/loading-card";
import { Page } from "@/components/blocks/page";
import { PageHeader } from "@/components/blocks/page-header";
import { WorkflowDiagram } from "@/components/shared/agents/workflow-diagram";
import { isApiError } from "@/lib/api";
import { useTitle } from "@/hooks/use-title";
import { WORDING } from "@/lib/wording";

import { ACTIVE_FLOW_STATUSES } from "../api/activity-api";
import { useWorkflowRun } from "../api/use-activity";
import { AgentStepLog } from "../components/agent-step-log";
import { WorkflowRunSteps } from "../components/workflow-run-steps";
import { FlowStatusPill } from "../components/flow-status-pill";
import { RunReason } from "../components/run-reason";
import { WorkflowRunSummary } from "../components/workflow-run-summary";
import { groupStates, nodeStates, stepHref } from "../helpers/activity";
import { formatDateTime } from "@/lib/format";
import { useNow } from "../hooks/use-now";

export function WorkflowRunPage() {
  const { id = "" } = useParams();
  const [search] = useSearchParams();
  const navigate = useNavigate();
  const query = useWorkflowRun(id);
  const run = query.data;
  const active = run ? ACTIVE_FLOW_STATUSES.has(run.status) : false;
  const now = useNow(active);
  const titleRef = useRef<HTMLHeadingElement>(null);
  useTitle(run ? (run.subject?.words ?? run.workflow_title) : WORDING.activity);

  const agentSteps = run?.steps.filter((step) => step.kind === "agent") ?? [];
  const asked = search.get("step");
  // The step asked for, else the step at work, else the last one that ran.
  const selectedStep =
    agentSteps.find((step) => step.id === asked) ??
    agentSteps.find((step) => ACTIVE_FLOW_STATUSES.has(step.status)) ??
    agentSteps.at(-1);
  const selected = selectedStep?.id ?? null;
  // The tab the person chose holds until another step is asked for, which opens its log.
  const [choice, setChoice] = useState<{
    tab: string;
    step: string | null;
  } | null>(null);
  const tab =
    choice && choice.step === asked
      ? choice.tab
      : selectedStep || !run?.flow
        ? "log"
        : "graph";

  useEffect(() => {
    if (run && run.id !== id) {
      void navigate(stepHref(run.id, asked ?? id), { replace: true });
    }
  }, [run, id, asked, navigate]);

  const trail = [
    { to: "/activity", label: WORDING.activity },
    ...(run
      ? [
          {
            to: `/activity/${encodeURIComponent(run.workflow)}`,
            label: run.workflow_title,
          },
        ]
      : []),
  ];

  if (!run) {
    const gone = isApiError(query.error) && query.error.status === 404;
    return (
      <Page>
        <PageHeader trail={trail} title={WORDING.activity} />
        {gone ? (
          <EmptyState icon={SearchX} title="This run no longer exists" />
        ) : query.isPending ? (
          <LoadingCard>Loading the run</LoadingCard>
        ) : (
          <LoadError query={query}>The run could not be loaded.</LoadError>
        )}
      </Page>
    );
  }
  const log: ReactNode = selectedStep ? (
    <AgentStepLog
      key={selectedStep.id}
      runId={selectedStep.id}
      title={selectedStep.name}
      titleRef={titleRef}
    />
  ) : (
    <p className="text-sm text-muted-foreground">
      No agent has worked in this run yet.
    </p>
  );
  return (
    <Page fill>
      <PageHeader
        trail={trail}
        titleRef={titleRef}
        title={run.subject?.words ?? run.workflow_title}
        description={`${run.workflow_title}, started ${formatDateTime(run.created_at)}`}
        actions={<FlowStatusPill status={run.status} />}
      />
      <FitArea>
        <RunReason run={run} />
        {query.isRefetchError ? (
          <p className="text-xs text-warning" role="status">
            Could not refresh this run; it tries again in a moment.
          </p>
        ) : null}
        <div
          className="flex min-w-0 flex-col gap-5 lg:grid lg:grid-cols-[18rem_minmax(0,1fr)] fit:min-h-0 fit:flex-1 fit:grid-rows-[minmax(0,1fr)]"
          data-workflow-status={run.status}
        >
          <FitPanel
            className="flex min-w-0 flex-col gap-4 *:shrink-0"
            plainClassName="flex min-w-0 flex-col gap-4"
          >
            <WorkflowRunSummary run={run} now={now} />
            <WorkflowRunSteps
              runId={run.id}
              steps={run.steps}
              selected={selected}
              now={now}
            />
          </FitPanel>
          {run.flow ? (
            <FitTabs
              label="Views of this run"
              value={tab}
              onValueChange={(next) => {
                setChoice({ tab: next, step: asked });
              }}
              tabs={[
                { value: "log", label: "Step log", content: log },
                {
                  value: "graph",
                  label: "Workflow graph",
                  content: (
                    <WorkflowDiagram
                      title={run.workflow_title}
                      flow={run.flow}
                      runs={nodeStates(run, now)}
                      groupRuns={groupStates(run, now)}
                      selected={selectedStep?.node ?? undefined}
                      linkAgents={false}
                    />
                  ),
                },
              ]}
            />
          ) : (
            <div className="flex min-w-0 flex-col fit:min-h-0">{log}</div>
          )}
        </div>
      </FitArea>
    </Page>
  );
}
