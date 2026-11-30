/**
 * The three groups of the Applications page and the stage of each application in a few words, as
 * pure functions: the pill beside a card's title, the applications that ended, and the word of
 * each end. The card's own sentence says the rest. No dashes as separators.
 */
import type { Application } from "../api/apply-api";
import type { QueueItem } from "../api/queue-api";
import { agentAsked, agentWaits } from "./agent-wait";
import { isDeciding } from "./queue-state";

/** The tints of the page's status pills (components/blocks/status-pill.tsx). */
export type Tone =
  "neutral" | "accent" | "success" | "warning" | "info" | "danger";

export interface Stage {
  text: string;
  tone: Tone;
}

const NEEDS_ANSWER: Stage = { text: "Needs your answer", tone: "warning" };
const NEEDS_YOU: Stage = { text: "Needs you", tone: "warning" };

/** A26: "Next in line", "Place 3 in line"; none when the api gave no place. */
function placeStage(place: number | null | undefined): Stage | null {
  if (!place) return null;
  return place === 1
    ? { text: "Next in line", tone: "accent" }
    : { text: `Place ${place} in line`, tone: "info" };
}

/** Where a queued application stands, in a few words (the card's sentence says why). */
function queuedStage(item: QueueItem): Stage {
  if (item.mode === "manual" && item.needs === "session_ended")
    return NEEDS_YOU;
  if (item.needs === "browser_line")
    return placeStage(item.place) ?? { text: "In line", tone: "info" };
  if (item.needs?.startsWith("documents:"))
    return { text: "Writing documents", tone: "info" };
  return { text: "Starting", tone: "info" };
}

/** The pill beside a card's title: what the application waits for, or what the app does now. */
export function stageOf(item: QueueItem): Stage {
  if (item.rehearsal === true || agentWaits(item) || agentAsked(item))
    return NEEDS_ANSWER;
  switch (item.state) {
    case "ready":
      if (isDeciding(item) || item.mode === "direct")
        return { text: "Checking", tone: "info" };
      return item.review_agent === true
        ? { text: "Ready to confirm", tone: "warning" }
        : { text: "Ready to approve", tone: "warning" };
    case "needs_person":
      return NEEDS_YOU;
    case "submit_unknown":
      return { text: "May have been sent", tone: "warning" };
    case "refused_by_site":
      return { text: "Refused by the site", tone: "danger" };
    case "queued":
      return queuedStage(item);
    case "filling":
      return item.mode === "manual"
        ? { text: "In your browser", tone: "info" }
        : { text: "Filling the form", tone: "info" };
    case "approved":
    case "held":
    case "submitting":
      return { text: "Sending", tone: "info" };
    default:
      return { text: "Under way", tone: "info" };
  }
}

/** The states an application ends in, as the queue no longer lists them. */
const ENDS: Record<string, Stage> = {
  submitted: { text: "Sent", tone: "success" },
  cancelled: { text: "Cancelled", tone: "neutral" },
  posting_closed: { text: "Posting closed", tone: "neutral" },
  blocked: { text: "Not sent", tone: "neutral" },
  rehearsed: { text: "Not sent", tone: "neutral" },
  failed: { text: "Failed", tone: "danger" },
};

/** The word of an ended application ("Sent", "Cancelled"), or null for one that has not ended. */
export const endOf = (application: Application): Stage | null =>
  (Object.hasOwn(ENDS, application.state) ? ENDS[application.state] : null) ??
  null;

/**
 * The person's newest applications that ended, newest first, those the queue still lists left
 * out (a rehearsal waiting for its answer is `rehearsed` and still the person's).
 */
export function endedOf(
  recent: readonly Application[],
  queued: readonly { id: string }[],
): Application[] {
  const inQueue = new Set(queued.map((item) => item.id));
  return recent.filter(
    (application) =>
      endOf(application) !== null && !inQueue.has(application.id),
  );
}

/** When it ended: the send for a sent one, else its last change. */
export const endedAt = (application: Application) =>
  application.submitted_at ?? application.updated_at;
