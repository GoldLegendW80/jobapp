import { NavLink } from "react-router";

import { Skeleton } from "@/components/ui/skeleton";

import type { Workflow } from "../api/activity-api";

const LINK =
  "flex min-h-9 items-center rounded-full px-3 text-sm outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-[current=page]:bg-brand aria-[current=page]:font-medium aria-[current=page]:text-brand-foreground @4xl:rounded-md";

/**
 * The workflows of Activity, a filter: All workflows, then each one. Pills that wrap on a narrow
 * body (nothing scrolls sideways), a column in the side rail.
 */
export function WorkflowNav({
  workflows,
  loading,
}: {
  workflows: Workflow[];
  loading: boolean;
}) {
  return (
    <nav
      aria-label="Workflows"
      className="flex min-w-0 flex-col gap-2 rounded-xl border bg-card p-3"
    >
      <span
        aria-hidden="true"
        className="px-1 text-[11px] font-medium tracking-[0.1em] text-muted-foreground uppercase"
      >
        Workflows
      </span>
      <ul className="flex flex-wrap gap-1 @4xl:flex-col">
        <li>
          <NavLink to="/activity" end className={LINK}>
            All workflows
          </NavLink>
        </li>
        {loading
          ? [0, 1, 2].map((index) => (
              <li key={index} className="px-3 py-2">
                <Skeleton className="h-4 w-32" />
              </li>
            ))
          : workflows.map((workflow) => (
              <li key={workflow.key}>
                <NavLink
                  to={`/activity/${encodeURIComponent(workflow.key)}`}
                  className={LINK}
                >
                  {workflow.title}
                </NavLink>
              </li>
            ))}
      </ul>
    </nav>
  );
}
