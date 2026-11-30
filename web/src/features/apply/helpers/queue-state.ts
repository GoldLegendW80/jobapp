/**
 * What a card of the review queue shows, as pure functions: which actions an item offers, the
 * line of each document with its check, what is left for the person, and how often the page
 * reads the queue again. The api's own sentences (a reason, a refusal) are shown as they come,
 * and a reason without one gets a label here.
 * No dashes as separators.
 */
import type { Approval, CancelResult } from "../api/apply-api";
import { agentAsked, agentWaits, showsAsk } from "./agent-wait";
import { cancelKindOf } from "./apply-section-rules";
import { blockingFields, documentLine } from "./apply-state";
import { DECISIONS, type Confirmation } from "./decisions";
import type {
  DocumentCheck,
  Queue,
  QueueItem,
  ReadyResult,
} from "../api/queue-api";

export const QUEUE_POLL_MS = 3000;
/** Pace expiry is not exposed by the api; keep following it without rapid polling. */
export const QUEUE_WAIT_POLL_MS = 30_000;
/** The shell's count follows the queue page at once; elsewhere it is read again this often. */
export const COUNT_POLL_MS = 60_000;
const WAITING = new Set([
  "ready",
  "needs_person",
  "refused_by_site",
  "submit_unknown",
]);

/** The item waits for the person (a Full auto rehearsal waits for its answer); the api lists these first. */
export const isWaiting = (item: QueueItem) =>
  (WAITING.has(item.state) && !isDeciding(item)) ||
  agentWaits(item) ||
  item.rehearsal === true ||
  (item.mode === "manual" && item.needs === "session_ended");

/** A Full auto item filled and `ready` for the app's own decision: under way, not the person's. */
export const isDeciding = (item: QueueItem) =>
  item.state === "ready" && item.mode === "full_auto";

/** A Full auto item in its hold: the countdown shows it, with its own Cancel. */
export const isHeld = (item: QueueItem) =>
  item.state === "held" && Boolean(item.hold_until);

/** Wait for known holds on the server's clock, then follow the worker's next transition. */
export function queuePoll(
  queue: Queue | undefined,
  pageNow: number,
  offset = 0,
): number | false {
  let next = Number.POSITIVE_INFINITY;
  for (const item of queue?.items ?? []) {
    if (isWaiting(item)) continue;
    let interval = QUEUE_POLL_MS;
    if (item.state === "held") {
      const end = Date.parse(item.hold_until ?? "");
      const left = end - (pageNow + offset);
      const afterHold =
        item.needs === "host_pace" ? QUEUE_WAIT_POLL_MS : QUEUE_POLL_MS;
      interval = !Number.isFinite(end)
        ? QUEUE_WAIT_POLL_MS
        : left > 0
          ? left
          : afterHold;
    } else if (item.state === "approved" && item.needs === "host_pace") {
      interval = QUEUE_WAIT_POLL_MS;
    }
    next = Math.min(next, interval);
  }
  return Number.isFinite(next) ? next : false;
}

/** The form is filled and its answers can be read and corrected (not the apply agent's wait, A25). */
export const isReviewable = (item: QueueItem) =>
  (item.state === "ready" && !isDeciding(item)) ||
  (item.state === "needs_person" && !showsAsk(item));

/**
 * An item "Approve all ready" may name (owner, 2026-11-05): a Review first form filled and
 * waiting for the person's approval, with every required answer given and saved, its documents
 * written and needing no look, read just now (`approval`, the form the confirmation shows). An
 * e-mail application keeps its own Approve, where its recipient is confirmed; a rehearsal its
 * own question; Review first's apply agent (A20) its Confirm on the job page.
 */
export function readyForAll(
  item: QueueItem,
  approval: Approval | undefined,
  unsaved: number,
): approval is Approval {
  return (
    approval !== undefined &&
    item.state === "ready" &&
    approval.state === "ready" &&
    item.mode === "review" &&
    // Review first's apply agent (A20): its one approval is Confirm and send on the job page.
    item.review_agent !== true &&
    !item.dry_run &&
    !approval.dry_run &&
    item.rehearsal !== true &&
    item.ats !== "email" &&
    item.required_left === 0 &&
    blockingFields(approval.answers).length === 0 &&
    unsaved === 0 &&
    Object.keys(approval.documents).length > 0 &&
    !item.documents_review
  );
}

/** "Example Robotics, Data engineer: approved, it is being sent." for one result of the batch. */
export function readyResultLine(
  item: { company: string; title: string },
  result: ReadyResult,
): string {
  const who = `${item.company}, ${item.title}`;
  if (result.approved) return `${who}: approved, it is being sent.`;
  return `${who}: left out. ${result.detail ?? OTHER_LEFT_OUT}`;
}

/** A refusal the api sent without a sentence. */
export const OTHER_LEFT_OUT = "It was not approved: open it to see why.";

/** Reject is the api's for a filled form not yet approved. */
export const canReject = isReviewable;

/** Cancel stops an item at any moment before an end (a held one has the countdown's Cancel). */
export const canCancel = (item: QueueItem) => {
  const kind = cancelKindOf(item);
  return (kind === "cancel" || kind === "cancelAfterSend") && !isHeld(item);
};

/** "It was not sent": the person's own word ends an item the app could not confirm. */
export const canSayNotSent = (item: QueueItem) =>
  cancelKindOf(item) === "notSent";

const CANCEL: Confirmation = {
  title: "Cancel this application?",
  sentence: "Nothing is sent, and it leaves the queue.",
  confirm: "Cancel the application",
};

/** What the card's Cancel asks: once the assistant acted on a send button, that it may be sent. */
export const cancelAsk = (item: QueueItem, afterSend = false): Confirmation =>
  cancelKindOf(item, afterSend) === "cancelAfterSend"
    ? DECISIONS.cancelAfterSend
    : CANCEL;

/** Cancel all on the Under way section (A24): each item there that its own Cancel stops. */
export const cancelAllOf = (items: readonly QueueItem[]) =>
  items.filter((item) => {
    const kind = cancelKindOf(item);
    return kind === "cancel" || kind === "cancelAfterSend";
  });

/** At least this many: one item has its own Cancel. */
export const CANCEL_ALL_FROM = 2;

/** "Example Robotics, Data engineer: cancelled, nothing was sent." for one result of Cancel all. */
export function cancelResultLine(
  item: { company: string; title: string },
  result: CancelResult,
): string {
  const who = `${item.company}, ${item.title}`;
  if (!result.stopped)
    return `${who}: not cancelled. ${result.detail ?? OTHER_NOT_CANCELLED}`;
  return result.state === "submit_unknown"
    ? `${who}: stopped, but it may have been sent. Check the site or your mail.`
    : `${who}: cancelled, nothing was sent.`;
}

/** A refusal of Cancel all the api sent without a sentence. */
export const OTHER_NOT_CANCELLED = "Open it to see where it stands.";

/**
 * What the posting's page shows and the card does not: the live view, the run report and the
 * screenshot after the click. An item after the click also offers its decisions on the card.
 */
export const needsPostingPage = (item: QueueItem) =>
  item.mode === "manual" ||
  ["needs_person", "refused_by_site", "submit_unknown"].includes(item.state);

/** The app could not confirm the click: the person says it was submitted (the posting's "unknown"). */
export const canConfirmSubmitted = (item: QueueItem) =>
  item.state === "submit_unknown";

/** "Try again" after the click, as on the posting's page: a new approval, never the same one; and
 * once the assistant stopped waiting for the person (A25). */
export const canRetry = (item: QueueItem) =>
  item.state === "submit_unknown" ||
  item.state === "refused_by_site" ||
  agentAsked(item);

const FITS: Record<string, string> = {
  one_page: "fits on one page",
  overflow: "runs over one page",
};

/** A document needs a look: it runs over its page, its page is not checked, or it has corrections. */
export const needsLook = (check: DocumentCheck) =>
  check.fit !== "one_page" || check.corrections > 0;

/**
 * Only Review first asks the person to look at the documents before approving: in Full auto and
 * one click Apply the Like or the click is the approval of them as they are (owner, 2026-11-09).
 * And only while there is something to approve: a filled form waiting for it (A32, owner
 * 2026-11-30: no sentence asks for an approval the person cannot give).
 */
export const asksDocumentLook = (item: QueueItem) =>
  item.mode === "review" && item.state === "ready";

/**
 * "CV version 3: fits on one page", "Letter version 2: runs over one page, 1 correction to look
 * at"; without `toLookAt`, the corrections are left out.
 */
export function checkLine(
  kind: string,
  check: DocumentCheck,
  toLookAt = true,
): string {
  const parts = [FITS[check.fit ?? ""] ?? "page not checked yet"];
  if (toLookAt && check.corrections > 0) {
    parts.push(
      check.corrections === 1
        ? "1 correction to look at"
        : `${check.corrections} corrections to look at`,
    );
  }
  return `${documentLine(kind, check)}: ${parts.join(", ")}`;
}

/** "2 fields left for you, 1 of them required", or null when nothing is left. */
export function leftLine(item: QueueItem): string | null {
  if (item.left <= 0) return null;
  if (item.left === 1) {
    return item.required_left > 0
      ? "1 field left for you, required."
      : "1 field left for you, optional.";
  }
  const required =
    item.required_left > 0
      ? `, ${item.required_left} of them required`
      : ", all optional";
  return `${item.left} fields left for you${required}.`;
}

/**
 * The reasons the api sends without a sentence: what the fill or the submit lease stopped on
 * before any click (api/app/apply/run.py and submit.py), and `other`, the summary's reason of an
 * item sent to the person without a code.
 */
const REASONS: Record<string, string> = {
  session_ended:
    "Your browser session ended. Reopen it, record your application or close it.",
  captcha: "The site asked for a captcha, so it waits for you.",
  signin: "The site asked you to sign in, so it waits for you.",
  email_code:
    "The site sent a code by e-mail that only you can read, so it waits for you.",
  required_left: "A required question was left for you to answer.",
  payment_requested: "The site asked for a payment, so it waits for you.",
  no_adapter: "The app does not know this form yet, so it waits for you.",
  needs_person: "The form needed you before it could go on.",
  form_changed: "The form changed since it was filled, so it waits for you.",
  no_documents:
    "The CV or the letter of this form could not be read, so it waits for you.",
  no_capability:
    "The browser could not be made ready for the click, so it waits for you.",
  put_file_failed:
    "A file could not be attached to the form, so it waits for you.",
  failed: "The form could not be opened, so it waits for you.",
  ended: "The browser session ended before the click, so it waits for you.",
  host_not_allowed: "The form moved to another site, so it waits for you.",
  unreadable: "The page could not be read, so it waits for you.",
  other: "Another reason: open it to see where it stopped.",
};

/** A code this page does not know yet: said in words, never shown raw. */
export const OTHER_REASON =
  "The app stopped before the click, so it waits for you.";

/** Why a filled item came back to the person: the api's sentence, else a label of its code. */
export function reasonLine(reason: QueueItem["reason"]): string | null {
  if (!reason) return null;
  if (reason.sentence) return reason.sentence;
  const label = Object.hasOwn(REASONS, reason.code)
    ? REASONS[reason.code]
    : undefined;
  return label ?? OTHER_REASON;
}
