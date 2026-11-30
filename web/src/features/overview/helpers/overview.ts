/**
 * What the Overview shows, as pure functions: the postings it counts, the searches' bars, the
 * best matches, what needs the person and where each application stands. No dashes as separators.
 */
import type { WorkflowRun } from "@/features/agents/api/activity-api";
import type { Application } from "@/features/apply/api/apply-api";
import type { QueueItem } from "@/features/apply/api/queue-api";
import { agentWaits } from "@/features/apply/helpers/agent-wait";
import { isDeciding, isWaiting } from "@/features/apply/helpers/queue-state";
import type { JobListItem } from "@/features/jobs/api/jobs-api";
import type { Sweep } from "@/features/jobs/api/sweeps-api";
import {
  EMPTY_FILTERS,
  foundToday,
  localIsoDate,
  toSearchParams,
  type JobFilters,
} from "@/features/jobs/helpers/filters";
import type { JobStatus } from "@/features/jobs/helpers/labels";

/** The statuses of a posting not yet applied to, nor closed, rejected or skipped. */
export const OPEN_STATUSES: JobStatus[] = [
  "found",
  "shortlisted",
  "cv_ready",
  "staged",
];

/** Open to apply: an open status and no application; the best fit first. */
export const OPEN_FILTERS: JobFilters = {
  ...EMPTY_FILTERS,
  statuses: OPEN_STATUSES,
  applications: ["none"],
  sort: "fit",
};

/** The postings whose newest application was sent. */
export const SENT_FILTERS: JobFilters = {
  ...EMPTY_FILTERS,
  applications: ["sent"],
};

/** The same postings, those found on the person's `today` only. */
export const ofToday = (filters: JobFilters, now: Date): JobFilters =>
  foundToday(filters, localIsoDate(now));

/** The Jobs list showing `filters`. */
export const jobsLink = (filters: JobFilters): string => {
  const query = toSearchParams(filters).toString();
  return query ? `/jobs?${query}` : "/jobs";
};

/** A moment, when it falls on the person's `today`. */
const isToday = (iso: string | null | undefined, now: Date): boolean => {
  if (!iso) return false;
  const date = new Date(iso);
  return (
    !Number.isNaN(date.getTime()) && localIsoDate(date) === localIsoDate(now)
  );
};

/** The applications the site took today, from the person's newest ones. */
export const sentToday = (applications: readonly Application[], now: Date) =>
  applications.filter(
    (one) => one.state === "submitted" && isToday(one.submitted_at, now),
  ).length;

/** The applications waiting for the person that started today. */
export const waitingSinceToday = (items: readonly QueueItem[], now: Date) =>
  items.filter((item) => isWaiting(item) && isToday(item.created_at, now))
    .length;

/** One search's bar: its day, what it found, and of which new (the chart's `BarDatum`). */
export interface SearchBar {
  id: string;
  label: string;
  value: number;
  part: number;
}

/** How many searches the chart shows. */
export const SEARCH_BARS = 6;

/** What one search found: every website's postings, or what an older row counted. */
const foundBy = (sweep: Sweep) =>
  sweep.sources.length
    ? sweep.sources.reduce((total, source) => total + source.found, 0)
    : sweep.seen;

const DAY = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
});

/** One bar per search that ended (the newest `SEARCH_BARS`, oldest first): found, and of which new. */
export function searchBars(sweeps: readonly Sweep[]): SearchBar[] {
  return sweeps
    .filter((sweep) => sweep.finished_at !== null)
    .slice(0, SEARCH_BARS)
    .reverse()
    .map((sweep) => {
      const found = foundBy(sweep);
      return {
        id: sweep.id,
        label: DAY.format(new Date(sweep.started_at)),
        value: Math.max(found, sweep.new),
        part: sweep.new,
      };
    });
}

/** The index of the bar that found most (the first of equals), or none. */
export function peak(bars: readonly SearchBar[]): number | undefined {
  let best: number | undefined;
  bars.forEach((bar, index) => {
    if (best === undefined || bar.value > (bars[best]?.value ?? 0))
      best = index;
  });
  return best;
}

/** How many matches the card shows. */
export const BEST_MATCHES = 5;

/** The best of `items` by blend, then by fit; a posting with no fit is no match. */
export function bestByBlend(items: readonly JobListItem[]): JobListItem[] {
  return items
    .filter((item) => item.fit !== null)
    .sort(
      (a, b) =>
        (b.blend ?? -1) - (a.blend ?? -1) || (b.fit ?? 0) - (a.fit ?? 0),
    )
    .slice(0, BEST_MATCHES);
}

/** Where an application stands, in two or three words, with the tint of its pill. */
export interface StateWords {
  label: string;
  tone: "neutral" | "warning" | "info" | "danger";
}

const SIGN_IN = new Set(["signin", "browser_signin"]);

/** The application waits for a sign in only the person can make. */
const asksSignIn = (item: QueueItem) => SIGN_IN.has(item.needs ?? "");

export function stateWords(item: QueueItem): StateWords {
  if (asksSignIn(item)) return { label: "Sign in", tone: "danger" };
  if (item.rehearsal === true) return { label: "Your answer", tone: "warning" };
  if (isDeciding(item)) return { label: "Checking", tone: "info" };
  if (agentWaits(item)) return { label: "Needs you", tone: "danger" };
  switch (item.state) {
    case "ready":
      return { label: "To review", tone: "warning" };
    case "needs_person":
      return { label: "Needs you", tone: "danger" };
    case "submit_unknown":
    case "refused_by_site":
      return { label: "Check it", tone: "danger" };
    case "queued":
      return item.needs?.startsWith("documents:")
        ? { label: "Writing documents", tone: "warning" }
        : { label: "In the queue", tone: "neutral" };
    case "filling":
      return { label: "Filling", tone: "info" };
    case "held":
      return { label: "Full auto", tone: "info" };
    case "approved":
    case "submitting":
      return { label: "Sending", tone: "info" };
    default:
      return isWaiting(item)
        ? { label: "Needs you", tone: "danger" }
        : { label: "Under way", tone: "neutral" };
  }
}

/** The word of the button that answers an application waiting for the person. */
export function answerWord(item: QueueItem): string {
  if (asksSignIn(item)) return "Sign in";
  if (item.state === "ready" && item.rehearsal !== true) return "Review";
  if (item.state === "submit_unknown" || item.state === "refused_by_site")
    return "Check";
  return "Answer";
}

/** The person's turn: waiting for them, or for a sign in before the form is filled. */
export const needsPerson = (item: QueueItem) =>
  isWaiting(item) || item.needs === "browser_signin";

/** The applications the app works on, the person's turn aside. */
export const underWay = (items: readonly QueueItem[]) =>
  items.filter((item) => !needsPerson(item));

/** How far back a failed run still asks for a look. */
export const FAILED_WITHIN_MS = 2 * 24 * 60 * 60 * 1000;

const sameWork = (a: WorkflowRun, b: WorkflowRun) =>
  a.workflow === b.workflow &&
  (a.subject?.words ?? null) === (b.subject?.words ?? null);

/**
 * The workflow runs that failed within `FAILED_WITHIN_MS` of `now`, newest first, unless a later
 * run of the same work (its workflow and subject) succeeded. `runs` come newest first.
 */
export function failedRuns(
  runs: readonly WorkflowRun[],
  now: number,
): WorkflowRun[] {
  return runs.filter((run, index) => {
    if (run.status !== "failure") return false;
    const ended = Date.parse(run.finished_at ?? run.created_at);
    if (Number.isNaN(ended) || now - ended > FAILED_WITHIN_MS) return false;
    return !runs
      .slice(0, index)
      .some(
        (later) =>
          sameWork(later, run) &&
          (later.status === "success" || later.status === "partial"),
      );
  });
}
