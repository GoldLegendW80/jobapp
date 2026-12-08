/**
 * Relaunch past applications together (apply A40, owner 2026-12-07): which applications the
 * person may select, the Failed quick view, the bound of one click, and the words of the
 * confirmation and of its answer, as pure functions. No dashes as separators.
 */
import { plural } from "@/features/jobs/helpers/selection";

import type { Application } from "../api/apply-api";
import {
  RELAUNCH_LIMIT,
  type Relaunched,
  type RelaunchMode,
  type RelaunchResult,
} from "../api/relaunch-api";
import { endOf } from "./queue-groups";

/** Nothing was sent: a relaunch is a new application on the same posting. */
const NEW_FROM = new Set(["failed", "blocked", "cancelled"]);
/** The Failed quick view: failed, and blocked (a guardrail stopped it, nothing was sent). */
const FAILED = new Set(["failed", "blocked"]);

/** The owner's selectable states (2026-12-07): never one sent, closed or under way. */
export const isRelaunchable = (state: string): boolean =>
  NEW_FROM.has(state) || state === "submit_unknown";

export type EndedView = "all" | "failed";

/** Whether an ended application shows in the quick view. */
export const inView = (application: Application, view: EndedView): boolean =>
  view === "all" || FAILED.has(application.state);

/** One application the person may select, with its posting's names once the page has them. */
export interface Relaunchable {
  application: Application;
  title: string | null;
  company: string | null;
}

/** Its last end in words, as the page's pill says it. */
export const endWord = (application: Application): string =>
  application.state === "submit_unknown"
    ? "May have been sent"
    : (endOf(application)?.text ?? "Ended");

/**
 * Select all of the quick view: the selection with every relaunchable one shown, in the order
 * shown, up to the bound of one click. `cut` says some were left unselected for it.
 */
export function selectAll(
  selected: ReadonlySet<string>,
  shown: readonly string[],
): { next: Set<string>; cut: boolean } {
  const next = new Set(selected);
  let cut = false;
  for (const id of shown) {
    if (next.has(id)) continue;
    if (next.size >= RELAUNCH_LIMIT) {
      cut = true;
      break;
    }
    next.add(id);
  }
  return { next, cut };
}

export const LIMIT_LINE = `At most ${String(RELAUNCH_LIMIT)} at a time: relaunch these, then select the others.`;

/** "Relaunch 3 applications". */
export const relaunchLabel = (count: number): string =>
  `Relaunch ${plural(count, "application")}`;

/** What the mode does to each new application. */
export const MODES: Record<RelaunchMode, { label: string; does: string }> = {
  direct: {
    label: "One click Apply",
    does: "The assistant fills each form and sends it. Your confirmation here is your click on Apply for each posting listed.",
  },
  review: {
    label: "Review first",
    does: "The assistant fills each form, then you check it and send it.",
  },
};

/**
 * The mode the confirmation offers first: the person's Application settings, and none while they
 * are unread, so a setting the page does not know never defaults to sending without review.
 */
export const defaultMode = (
  reviewBeforeSend: boolean | undefined,
): RelaunchMode | null =>
  reviewBeforeSend === undefined
    ? null
    : reviewBeforeSend
      ? "review"
      : "direct";

/** Under each application that may have been sent. */
export const UNKNOWN_LINE =
  "It may have been sent: the assistant first looks on the site for the earlier send, and stops there if it finds one. The mode above does not change it.";

/** From this many on, the confirmation says how long the batch may take. */
export const BATCH_SAYS = 5;
/** A rough figure for one run of the assistant on a form, to say the order of the wait. */
export const MINUTES_EACH = 5;

function duration(minutes: number): string {
  if (minutes < 60) return `about ${String(minutes)} minutes`;
  const hours = Math.round(minutes / 60);
  return `about ${plural(hours, "hour")}`;
}

/** How long a large batch may take, or null for a small one. */
export function batchLine(count: number): string | null {
  if (count < BATCH_SAYS) return null;
  return `These ${String(count)} may take ${duration(count * MINUTES_EACH)}: the assistant works on one application at a time, a few minutes each. Documents they lack are written first, a few each minute, and when Anthropic is busy the assistant waits and tries again by itself.`;
}

/** "Relaunched 4 applications. 1 was not:", the first line of the answer. */
export function summaryLine(done: Relaunched): string {
  const started =
    done.started > 0
      ? `Relaunched ${plural(done.started, "application")}.`
      : "Nothing was relaunched.";
  if (done.refused === 0) return started;
  return `${started} ${String(done.refused)} ${done.refused === 1 ? "was" : "were"} not:`;
}

/** The sentence of an application refused. */
export const refusedDetail = (result: RelaunchResult): string =>
  result.detail ?? "It was not relaunched.";
