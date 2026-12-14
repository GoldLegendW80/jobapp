import { useQuery } from "@tanstack/react-query";

import {
  ACTIVITY_COUNT_POLL_MS,
  ACTIVITY_IDLE_POLL_MS,
  ACTIVITY_POLL_MS,
  ACTIVE_FLOW_STATUSES,
  activityCountKey,
  getActivityCount,
  getWorkflowRun,
  listWorkflowRuns,
  listWorkflows,
  workflowRunKey,
  workflowRunsKey,
  workflowsKey,
} from "./activity-api";

/** The workflows of the side list, in the api's order. */
export function useWorkflows() {
  return useQuery({
    queryKey: workflowsKey,
    queryFn: ({ signal }) => listWorkflows(signal),
    staleTime: 5 * 60_000,
  });
}

/**
 * The person's workflow runs, newest first: read again often while one is under way, else
 * slowly, so a run that starts after the page loaded shows; never while the document is hidden.
 */
export function useWorkflowRuns(workflow: string | null) {
  return useQuery({
    queryKey: workflowRunsKey(workflow),
    queryFn: ({ signal }) => listWorkflowRuns(workflow, signal),
    refetchInterval: (query) =>
      query.state.data?.some((run) => ACTIVE_FLOW_STATUSES.has(run.status))
        ? ACTIVITY_POLL_MS
        : ACTIVITY_IDLE_POLL_MS,
    refetchIntervalInBackground: false,
  });
}

/** One workflow run, its steps' statuses and durations read again while it is under way. */
export function useWorkflowRun(id: string) {
  return useQuery({
    queryKey: workflowRunKey(id),
    queryFn: ({ signal }) => getWorkflowRun(id, signal),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status && ACTIVE_FLOW_STATUSES.has(status)
        ? ACTIVITY_POLL_MS
        : false;
    },
  });
}

/**
 * How many of the person's workflow runs are under way (the Activity tab's count), and those
 * runs (Activity's Running now): one answer, so the two agree. The interval
 * stops while the document is hidden; the count, stale by then, is read again when it shows.
 */
export function useActivityCount() {
  return useQuery({
    queryKey: activityCountKey,
    queryFn: ({ signal }) => getActivityCount(signal),
    refetchInterval: ACTIVITY_COUNT_POLL_MS,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
    staleTime: ACTIVITY_COUNT_POLL_MS / 2,
  });
}
