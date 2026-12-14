import { CircleAlert, CircleCheck, Loader } from "lucide-react";

import { KeyFigure } from "@/components/blocks/key-figure";
import { Section } from "@/components/blocks/section";
import { type PillTone, StatusPill } from "@/components/blocks/status-pill";

import type { WorkflowRun } from "../api/activity-api";
import { groupRuns, type RunGroup } from "../helpers/activity";
import { WorkflowRunList } from "./workflow-run-list";

const GROUPS: readonly {
  key: RunGroup;
  title: string;
  figure: string;
  list: string;
  description: string;
  tone: PillTone;
  icon: typeof CircleAlert;
}[] = [
  {
    key: "attention",
    title: "Needs a look",
    figure: "Needs a look",
    list: "Runs that need a look",
    description:
      "These failed or ended with a problem. Open one to read why it stopped, what it was about and what started it.",
    tone: "danger",
    icon: CircleAlert,
  },
  {
    key: "active",
    title: "Under way",
    figure: "Under way",
    list: "Runs under way",
    description:
      "Waiting, queued or running. This page follows them by itself.",
    tone: "warning",
    icon: Loader,
  },
  {
    key: "ended",
    title: "Ended",
    figure: "Ended",
    list: "Ended runs",
    description: "Succeeded, had nothing to do, or cancelled.",
    tone: "success",
    icon: CircleCheck,
  },
];

/**
 * The count of each group over the runs loaded, as key figures; a phone reads them in each group's
 * title. `underWay`, when given, is the count of Running now, which the figure shows instead.
 */
export function RunFigures({
  runs,
  underWay,
}: {
  runs: WorkflowRun[];
  underWay?: number;
}) {
  const groups = groupRuns(runs);
  return (
    <div className="hidden gap-3 sm:grid sm:grid-cols-3">
      {GROUPS.map((group) => (
        <KeyFigure
          key={group.key}
          label={group.figure}
          value={
            group.key === "active" && underWay !== undefined
              ? underWay
              : groups[group.key].length
          }
          icon={group.icon}
          note={
            group.key === "active" && underWay !== undefined
              ? "Running now"
              : `Of the ${runs.length} latest runs`
          }
        />
      ))}
    </div>
  );
}

/**
 * Activity's runs in three groups, in this order: what failed or ended with a problem, what runs,
 * what ended. A group with no run is not shown. All of them sit in one region, "Workflow runs".
 */
export function RunGroups({
  runs,
  now,
  showWorkflow,
}: {
  runs: WorkflowRun[];
  now: number;
  showWorkflow: boolean;
}) {
  const groups = groupRuns(runs);
  return (
    <section aria-label="Workflow runs" className="flex min-w-0 flex-col gap-8">
      {GROUPS.map((group) =>
        groups[group.key].length ? (
          <Section
            key={group.key}
            title={
              <span className="flex items-center gap-2">
                {group.title}{" "}
                <StatusPill tone={group.tone} className="tabular-nums">
                  {groups[group.key].length}
                </StatusPill>
              </span>
            }
            description={group.description}
          >
            <WorkflowRunList
              runs={groups[group.key]}
              now={now}
              showWorkflow={showWorkflow}
              label={group.list}
            />
          </Section>
        ) : null,
      )}
    </section>
  );
}
