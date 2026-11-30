/**
 * /activity and /activity/:workflow, "Activity": the person's workflow runs, what needs a look
 * first (failed, done with a problem), then what runs, then what ended, each run opening its run
 * page. The workflows sit in the side rail as a filter. Outside production a "Test run" section
 * starts a test agent, as before.
 */
import { Bot, Info } from "lucide-react";
import { useParams } from "react-router";

import { EmptyState } from "@/components/blocks/empty-state";
import { LoadError } from "@/components/blocks/load-error";
import { Page, PageBody } from "@/components/blocks/page";
import { PageHeader } from "@/components/blocks/page-header";
import { useTitle } from "@/hooks/use-title";
import { WORDING } from "@/lib/wording";

import { ACTIVE_FLOW_STATUSES } from "../api/activity-api";
import { useWorkflowRuns, useWorkflows } from "../api/use-activity";
import { useAgents } from "../api/use-runs";
import { RunFigures, RunGroups } from "../components/run-groups";
import { TestRunCard } from "../components/test-run-card";
import { WorkflowNav } from "../components/workflow-nav";
import { WorkflowRunListLoading } from "../components/workflow-run-list";
import { useNow } from "../hooks/use-now";

export function ActivityPage() {
  const { workflow: key = null } = useParams();
  const workflows = useWorkflows();
  const runs = useWorkflowRuns(key);
  const agents = useAgents();
  const testAgents = (agents.data ?? []).filter((a) => a.test_only);
  const now = useNow(
    runs.data?.some((run) => ACTIVE_FLOW_STATUSES.has(run.status)) ?? false,
  );
  const workflow = workflows.data?.find((one) => one.key === key);
  const title = workflow?.title ?? WORDING.allWorkflows;
  useTitle(key ? `${title}, ${WORDING.activity}` : WORDING.activity);
  const listed = runs.data?.length ? runs.data : null;
  return (
    <Page>
      <PageHeader
        title={WORDING.activity}
        description={
          key
            ? `${title}${workflow?.sentence ? `: ${workflow.sentence}` : ""}`
            : "What the assistant and the app did for you: what needs a look first, then what runs, then what ended."
        }
      />
      {listed ? <RunFigures runs={listed} /> : null}
      <PageBody
        lead={
          <WorkflowNav
            workflows={workflows.data ?? []}
            loading={workflows.isPending}
          />
        }
        aside={
          <>
            {listed ? (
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
          </>
        }
      >
        {runs.isPending ? (
          <WorkflowRunListLoading />
        ) : runs.isError ? (
          <LoadError query={runs}>The activity could not be loaded.</LoadError>
        ) : listed ? (
          <RunGroups runs={listed} now={now} showWorkflow={!key} />
        ) : (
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
