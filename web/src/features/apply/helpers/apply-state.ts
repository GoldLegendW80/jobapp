/**
 * What the Apply section shows for each state of an application (SPEC-apply.md, "States"), as pure
 * functions: the phase that picks the panel, the status line, how often to read again, the
 * sentences for what stopped a run. The api's own sentences (a refusal, a gate answer) are shown
 * as they come; these are only the ones the page writes itself. No dashes as separators.
 */
import type {
  Answer,
  Application,
  ApplicationEvent,
  Approval,
  ApprovalDocument,
} from "../api/apply-api";
import { formatDateTime } from "@/lib/format";
import { usageLimitLine } from "@/lib/wording";

import { waitStatusLine } from "./agent-wait";

export const APPLY_POLL_MS = 1500;

export type Phase =
  | "idle"
  | "waiting"
  | "filling"
  | "needs"
  | "review"
  | "submitting"
  | "submitted"
  | "unknown"
  | "refused"
  | "other";

const PHASES: Record<string, Phase> = {
  queued: "waiting",
  filling: "filling",
  needs_person: "needs",
  ready: "review",
  approved: "submitting",
  held: "submitting",
  submitting: "submitting",
  submitted: "submitted",
  submit_unknown: "unknown",
  refused_by_site: "refused",
  cancelled: "idle",
  failed: "idle",
  blocked: "idle",
  posting_closed: "idle",
  rehearsed: "idle",
};

/** A state this page does not know is never treated as a state where something can be clicked. */
export function phaseOf(application: Application | null | undefined): Phase {
  if (!application) return "idle";
  // Full auto's decision and one click Apply's (mode `direct`) are the app's: nothing to approve,
  // the page follows it. A direct item the app hands to the person comes back as `review`.
  if (application.state === "ready" && decidedByApp(application))
    return "submitting";
  return PHASES[application.state] ?? "other";
}

/** An application the app sends by itself once filled: Full auto, or one click Apply (`direct`). */
export const decidedByApp = (application: Application) =>
  application.mode === "full_auto" || application.mode === "direct";

/** The phases in which the app works and the page reads again by itself. */
const BUSY: ReadonlySet<Phase> = new Set(["waiting", "filling", "submitting"]);

export function pollInterval(
  application: Application | null | undefined,
): number | false {
  return BUSY.has(phaseOf(application)) ? APPLY_POLL_MS : false;
}

/** The phases that have a form behind them to read: the fields, the documents, the screenshots. */
const WITH_FORM: ReadonlySet<Phase> = new Set([
  "needs",
  "review",
  "submitting",
  "submitted",
  "unknown",
  "refused",
]);

export const hasForm = (application: Application | null | undefined) =>
  WITH_FORM.has(phaseOf(application));

/** The run report is shown once the application reached the site or ended. */
const WITH_REPORT: ReadonlySet<Phase> = new Set([
  "submitted",
  "unknown",
  "refused",
]);

export const hasReport = (application: Application | null | undefined) =>
  WITH_REPORT.has(phaseOf(application));

const NEEDS: Record<string, string> = {
  captcha: "The site asks for a captcha, so the assistant stopped.",
  signin: "The site asks you to sign in, so the assistant stopped.",
  email_code: "The site sent a code by e-mail that only you can read.",
  required_left: "A required question is left for you to answer.",
  payment_requested: "The site asks for a payment, so the assistant stopped.",
  no_adapter: "The assistant does not know this form yet.",
  submit_not_designated:
    "The assistant could not identify the form's Submit button.",
  submit_not_highlighted:
    "The assistant could not show the Submit button for your review.",
};

const FAILURES: Record<string, string> = {
  documents_rendering:
    "your CV or letter was still being prepared after an hour",
  interrupted: "it was interrupted",
  internal_error: "something went wrong on our side",
  form_changed: "the form changed while it was being filled",
  code_shown: "the code you gave showed again, so the assistant stopped",
  // A38: a browser lost under the assistant, after the retries when nothing was sent.
  lease_ended: "the browser stopped working during it",
  unavailable: "the browser could not be reached",
  navigation_failed: "a page of the site did not load",
  navigation_timeout: "a page of the site took too long to load",
  anthropic_busy:
    "Anthropic was busy or rate limiting your credential each time the assistant tried, so try again in a few minutes",
  // A49: an application by itself from a combined score ends here where others wait for you.
  session_lost: "the browser session holding the form was lost",
  busy: "the browser was busy with your other applications",
  check_busy: "the check of the typed answers was busy",
  agent_failed: "the assistant could not finish the form",
  needs_person: "the form needed a step only you can do",
  signin:
    "the site asked you to sign in, which the assistant does not do for you",
  captcha: "the site showed a captcha, which the assistant does not solve",
  captcha_seen: "the site showed a captcha, which the assistant does not solve",
  email_code: "the site sent a code by e-mail that only you can read",
  forbidden: "the site refused access to its form",
  required_left: "a required question had no answer the assistant could give",
  fields_left: "a required question had no answer the assistant could give",
  payment_requested: "the site asked for a payment",
  submit_not_designated:
    "the assistant could not identify the form's Submit button",
  agent_designated: "the assistant chose the form's Submit button itself",
  unsupported_source: "the app does not apply on this site by itself",
  review_only_site: "the app does not apply on this site by itself",
  company_site_unverified:
    "the LinkedIn posting links to a site the app cannot match to its company",
  model_check_flagged:
    "the check of the typed answers still found a problem after the assistant corrected them",
  model_check_failed: "the check of the typed answers could not run",
  model_check_not_run: "the typed answers were not checked",
  authorisation_used: "the approval of this submission was already used",
  authorisation_invalid: "the approval of this submission was not valid",
  authorisation_expired: "the approval of this submission had expired",
  stale: "the form changed after its answers were approved",
  documents_changed: "your CV or letter changed after the approval",
  documents_review: "your CV or letter waits for your review",
  score_below:
    "the posting's combined score fell below your threshold to apply by itself",
  score_apply_off:
    "Apply by itself from a combined score was turned off after it started",
  outside_criteria: "the posting is outside the criteria of your search",
  work_permit:
    "the posting asks for a right to work your profile does not say you have",
  never_apply_text: "the posting's text mentions a term your rules exclude",
  company_cap:
    "your limit of applications for this company is reached, which you can change in Settings, Applying",
  full_auto_company: "the app already applied to this company recently",
  no_capability: "the app held no right to send this form",
  // Refusals that clear with time: `startsAgainLine` says when the app tries again, if it does.
  safety_ceiling: "today's safety ceiling of submissions was reached",
  linkedin_daily: "LinkedIn's limit of applications in 24 hours was reached",
  company_cap_role:
    "you chose to wait before applying again to this role at this company",
  paused_by_you: "you paused automatic applications",
  paused: "the administrator paused submissions",
  submit_disabled: "submissions were switched off on this server",
};

const PAUSES = new Set(["paused_by_you", "paused", "submit_disabled"]);

/**
 * A49: only when the api says Apply by itself starts the posting again (`starts_again_at`); a
 * pause's start waits for the pause to be lifted, whatever its time.
 */
function startsAgainLine(application: Application): string {
  const at = application.starts_again_at;
  if (!at) return "";
  if (PAUSES.has(application.error_code ?? ""))
    return " The app tries again by itself when the pause is lifted.";
  return ` The app tries again by itself from ${formatDateTime(at)}.`;
}

const BLOCKED_BY_RULE =
  "The last attempt was blocked by a rule. Nothing was sent.";

/** An application that ended before its form for want of documents (apply/run.py, `prepare`). */
const BLOCKED: Record<string, string> = {
  documents_not_written:
    "Your CV or letter could not be written, so nothing was sent. The posting's documents say why: write them again there, then apply.",
  no_documents:
    "This posting had no CV to send, so nothing was sent. Write one with the posting's documents, then apply.",
};

/**
 * A26: what the line of the person's own applications for the browser says, by its place, which
 * only the queue serves: the job page says the turn without it.
 */
function lineSentence(place: number | null | undefined): string {
  if (!place)
    return "Your documents are ready. Waiting for its turn of the browser.";
  if (place === 1)
    return "Your documents are ready. It goes to the browser next.";
  if (place === 2)
    return "Your documents are ready. Waiting for the browser: another of your applications goes first.";
  return `Your documents are ready. Waiting for the browser: ${place - 1} of your applications go first.`;
}

/**
 * What a queued application waits for: the api names it in `needs` while it waits, and the tick
 * keeps it true for every queued application (A26), with its `place` in line on the queue. Apply
 * on a posting without documents asks them first (owner, 2026-11-05: "Apply with no documents
 * writes them and then sends"); nothing is written before a credential is saved.
 */
function waitingLine(
  needs: string | null,
  mode?: string,
  place?: number | null,
  code?: string | null,
): string {
  if (needs === "browser_line") return lineSentence(place);
  if (needs === "browser_yours") {
    return "Your documents are ready. The browser is with another of your applications, which waits for you: this one goes on after it.";
  }
  if (needs === "documents:credential") {
    return "Waiting for your CV and letter to be written. Add a model credential in your account first.";
  }
  if (needs?.startsWith("documents:")) {
    return mode === "direct"
      ? "Writing your CV and letter, then sending. The form is filled and sent once they are ready."
      : "Waiting for your CV and letter to be written. The form is filled once they are ready.";
  }
  if (needs === "retry" && code === "anthropic_busy") {
    return "Anthropic is busy or rate limiting your credential, so the assistant tries again by itself in a few minutes. Nothing was sent.";
  }
  if (needs === "retry") {
    return "The last attempt did not finish, so the assistant tries again later by itself. Nothing was sent.";
  }
  if (needs === "browser_signin") {
    return "Waiting for you to finish signing in to a site in your browser. The form is filled after that.";
  }
  return "Waiting for a browser. Starting in a few seconds, and it can take up to a minute.";
}

/** Agents A15: the person's Claude credential waits for its usage limit's reset. */
function limitLine(resumesAt: string): string {
  return `${usageLimitLine(resumesAt)} Nothing was sent.`;
}

/** Apply myself: the person fills and sends the form, the app only records it (A9). */
const MANUAL_LINES: Record<string, string> = {
  queued: "Opening your browser on the form. It can take up to a minute.",
  filling:
    "The form is open in your browser below. You fill it and click its Submit button yourself.",
  cancelled:
    "You closed the last session without recording it as sent. Nothing was submitted by the app.",
};

/**
 * One click Apply (mode `direct`, issue #738): the assistant fills the form, the app checks it
 * and sends it, with no Approve step. The other states read as for Review first.
 */
const DIRECT_LINES: Record<string, string> = {
  filling:
    "The assistant is filling the form. It sends it by itself once it is filled.",
  ready: "Checking the form before sending it.",
  approved: "Sending the form.",
  submitting: "Sending the form.",
  submitted: "Sent. Below is what the assistant sent.",
};

/** The code of the person's own Cancel (api/app/apply/gate.py, A24). */
const CANCELLED_BY_YOU = "cancelled_by_person";
/** A24: the Cancel reached the run after the assistant read the site's confirmation (applier.py). */
const SENT_BEFORE_CANCEL = "sent_before_cancel";

/**
 * The status line under the section's title. `reviewAgent`: Review first filled by the apply
 * agent, whose one approval is Confirm and send (A20), so its line says confirm, not approve.
 */
export function statusLine(
  application: (Application & { place?: number | null }) | null | undefined,
  reviewAgent = false,
) {
  if (!application) return "No application yet.";
  if (
    application.mode === "manual" &&
    application.state === "queued" &&
    application.needs === "session_ended"
  )
    return "Your browser closed before the app saw the site's confirmation. Nothing is recorded as sent yet.";
  if (application.mode === "manual" && application.state in MANUAL_LINES)
    return MANUAL_LINES[application.state];
  if (
    application.state === "submitted" &&
    application.error_code === SENT_BEFORE_CANCEL
  )
    return "Applied: your Cancel came after the site had already confirmed it.";
  const wait = waitStatusLine(application);
  if (wait) return wait;
  if (application.mode === "direct" && application.state in DIRECT_LINES)
    return DIRECT_LINES[application.state];
  switch (application.state) {
    case "queued":
      if (application.resumes_at) return limitLine(application.resumes_at);
      return waitingLine(
        application.needs,
        application.mode,
        application.place,
        application.error_code,
      );
    case "filling":
      return "Filling the form. You can leave this page: the fill goes on, and you will find the result here.";
    case "needs_person": {
      const line = `${NEEDS[application.needs ?? ""] ?? "The form needs you before it can go on."} Nothing was sent.`;
      return application.mode === "direct"
        ? `${line} When you are done, the assistant goes on and sends it by itself.`
        : line;
    }
    case "ready":
      if (application.mode === "full_auto")
        return "Full auto: filled. The app checks it now, then sends it. You can cancel until it is sent.";
      return reviewAgent
        ? "Filled and waiting for you to confirm. Nothing is sent until you click Confirm and send."
        : "Filled and waiting for your approval. Nothing is sent until you approve.";
    case "approved":
    case "submitting":
      return "Approved. The form is filled again with exactly the answers you approved, then submitted.";
    case "held":
      return "Full auto: your Like approved it. It is checked once more and submitted now. You can cancel until it is sent.";
    case "submitted":
      return "Applied. The form was submitted.";
    case "submit_unknown":
      return application.error_code === CANCELLED_BY_YOU
        ? "You stopped it after a send button had been clicked. Check the site or your mail."
        : "We could not confirm this application. Look for a confirmation mail or on the site.";
    case "refused_by_site":
      return "The site showed errors after the click, so it did not accept the application. Check the screenshot, then try again.";
    case "cancelled":
      if (application.error_code === CANCELLED_BY_YOU)
        return "Cancelled by you. Nothing was sent.";
      if (application.error_code === "not_sent")
        return "You said it was not sent, so it ended. The app does not send it again by itself: apply again if you want to.";
      return "The last application was cancelled. Nothing was sent.";
    case "failed": {
      const why = FAILURES[application.error_code ?? ""];
      return `The last attempt failed${why ? `: ${why}` : ""}. Nothing was sent.${startsAgainLine(application)}`;
    }
    case "blocked":
      return BLOCKED[application.error_code ?? ""] ?? BLOCKED_BY_RULE;
    case "posting_closed":
      return "The site says this posting is closed. Nothing was sent.";
    case "rehearsed":
      return "The form was filled and checked, and nothing was sent.";
    default:
      return "This application is in a state this page does not know. Nothing more can be done here.";
  }
}

// --- why a filled form waits for the person -----------------------------------------------------

/**
 * Why a form the app would have sent by itself (one click Apply, Full auto) waits for the person:
 * the api hands it to review (`mode` review, state `ready`) with the reason in `error_code`. The
 * api's sentences (api/app/apply direct.py, full_auto.py, model_check.py, caps.py, gate.py,
 * resend.py), said for the job page. A code this page does not know is said in words, never shown raw.
 */
const REVIEW_REASONS: Record<string, string> = {
  email_review:
    "This posting asks for an application by e-mail, and the app never sends mail by itself, so it waits for you.",
  review_only_site:
    "The app does not send this site's form by itself yet, so you check it and send it.",
  company_site_unverified:
    "The LinkedIn posting links to a site the app cannot match to its company, so it waits for you.",
  agent_designated:
    "The app chose the submit button of this form itself, so you check it first.",
  agent_text:
    "The app wrote a free text answer on this form, so you check it first.",
  model_check_flagged:
    "The check of the app's free text answers found claims to look at, so you check them first.",
  model_check_failed:
    "The app could not finish checking its free text answers, so you check them first.",
  model_check_not_run:
    "The app's free text answers were not checked against your profile, so you check them first.",
  fields_left: "Some questions of this form were left, so it waits for you.",
  captcha_seen:
    "A captcha showed up while filling this form, so it waits for you.",
  never_apply_text:
    "The posting's text mentions a term your rules exclude, so it waits for you.",
  paused_by_you:
    "You paused automatic applications, so it waits for you. Turn them back on in Settings, Applying.",
  safety_ceiling:
    "Today's safety ceiling of submissions is reached, so it waits for you.",
  company_cap:
    "You set a limit of applications for this company and it is reached, so it waits for you.",
  company_cap_role:
    "You chose to wait before applying again to this role at this company, so it waits for you.",
  authorisation_expired:
    "The approval to send it expired, so you check it and send it.",
  authorisation_used:
    "The approval to send it was already used once, so you check it and send it.",
  submit_disabled:
    "Submissions are switched off on this server for now, so it waits for you.",
  paused:
    "Submissions are paused by the administrator for now, so it waits for you.",
  documents_changed:
    "A newer version of your documents was written after this form was filled, so it waits for you.",
  documents_review:
    "Your documents need a look before they are sent, so it waits for you.",
  linkedin_off: "LinkedIn is off for you, so it waits for you.",
  linkedin_paused:
    "LinkedIn is paused for a week after a security check, so it waits for you.",
  linkedin_daily:
    "LinkedIn's limit of applications in 24 hours is reached, so it waits for you.",
  below_min_fit:
    "This posting's fit is below your threshold for Full auto, so it waits for you.",
  outside_criteria:
    "This posting is outside the criteria of your search, so it waits for you.",
  work_permit:
    "This posting asks for a right to work your profile does not say you have, and offers no sponsorship, so it waits for you.",
  unsupported_source:
    "Full auto does not apply on this site yet, so it waits for you.",
  full_auto_off:
    "Full auto was turned off after this Like, so it waits for you.",
  full_auto_company:
    "Full auto already applied to this company recently, so it waits for you.",
  form_changed: "The form changed since it was filled, so it waits for you.",
  resend_expired:
    "The document check that stopped this application is gone, but your Like or your click on Apply is more than 7 days old, so it waits for your approval.",
  resend_changed:
    "The document check that stopped this application is gone, but its answers or your documents changed since your Like or your click on Apply, so it waits for your approval.",
  resend_full_auto_off:
    "The document check that stopped this application is gone, but Full auto was turned off after this Like, so it waits for your approval.",
  resend_used:
    "The document check that stopped this application is gone, but your Like or your click on Apply was already used, so it waits for your approval.",
};

export const OTHER_REVIEW_REASON =
  "The app stopped before sending it, so you check it and send it.";

/** The sentence of why a filled form waits for the person's approval, or null when none applies. */
export function reviewReason(
  application: Application | null | undefined,
): string | null {
  if (
    !application ||
    application.state !== "ready" ||
    application.mode !== "review" ||
    !application.error_code
  )
    return null;
  const known = Object.hasOwn(REVIEW_REASONS, application.error_code)
    ? REVIEW_REASONS[application.error_code]
    : undefined;
  return known ?? OTHER_REVIEW_REASON;
}

// --- the fields ---------------------------------------------------------------------------------

const SOURCES: Record<string, string> = {
  identity: "Your details",
  document: "Your documents",
  answers: "Your answers",
  bank: "Saved answer",
  agent: "Assistant",
  person: "You",
  left: "You answer",
};

export const sourceLabel = (source: string) => SOURCES[source] ?? source;

/** A value as the person reads it. */
export function valueText(value: unknown): string {
  if (value === null || value === undefined || value === "") return "";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (Array.isArray(value))
    return value.map(valueText).filter(Boolean).join(", ");
  if (typeof value === "object")
    return reportText(value) ?? JSON.stringify(value);
  if (typeof value === "string") return value;
  return typeof value === "number" ? String(value) : "";
}

/** One click Apply's report (A19): what the assistant did, then the confirmation's address. */
function reportText(value: object): string | null {
  const report = value as { summary?: unknown; confirmation_url?: unknown };
  if (typeof report.summary !== "string") return null;
  const page =
    typeof report.confirmation_url === "string" && report.confirmation_url
      ? ` Confirmation page: ${report.confirmation_url}`
      : "";
  return `${report.summary}${page}`.trim();
}

/** Left for the person and still empty. A value the person typed ends the leaving. */
export const isOpenField = (answer: Answer) =>
  answer.you_answer && valueText(answer.value) === "";

export const leftFields = (answers: readonly Answer[]) =>
  answers.filter(isOpenField);

/** What the row says after the answer went to Saved answers, or did not. */
export const REMEMBERED = {
  saved:
    "Saved for next forms: the next form with this question is filled with it.",
  kept: "Your saved answers already hold an answer to this question: it was kept.",
};

/** The kinds the api takes no value for: a file and a list of choices (`set_answer` of A6). */
const NOT_TYPED_KINDS = new Set(["file", "multi", "designated"]);

/**
 * Whether the person can type this answer here. It mirrors the api's refusal: a skipped widget
 * (`skipped:` key), a file and a list of choices answer 422 `unknown_field` or `wrong_type`, so
 * no input is offered for them and they never block Approve; they are answered on the site.
 */
export const isEditable = (answer: Answer) =>
  !answer.field_key.startsWith("skipped:") &&
  !answer.field_key.startsWith("designated:") &&
  !NOT_TYPED_KINDS.has(answer.kind);

/** Left, required, still empty and answerable here: the form cannot go without it, so Approve waits. */
export const blockingFields = (answers: readonly Answer[]) =>
  leftFields(answers).filter((answer) => answer.required && isEditable(answer));

const YES_NO_KINDS = new Set(["yes_no", "boolean", "checkbox"]);

/** The control an answer is typed with. */
export function editorKind(
  answer: Answer,
): "yes_no" | "select" | "long" | "text" {
  if (YES_NO_KINDS.has(answer.kind) || typeof answer.value === "boolean") {
    return "yes_no";
  }
  if ((answer.options ?? []).length > 0) return "select";
  if (answer.kind === "textarea" || valueText(answer.value).length > 80) {
    return "long";
  }
  return "text";
}

// --- the documents ------------------------------------------------------------------------------

const DOCUMENT_NAMES: Record<string, string> = { cv: "CV", letter: "letter" };

export function documentLine(kind: string, one: ApprovalDocument): string {
  const name = DOCUMENT_NAMES[kind] ?? kind;
  const version =
    typeof one.number === "number" ? ` version ${one.number}` : "";
  return `${name.charAt(0).toUpperCase()}${name.slice(1)}${version}`;
}

export function documentsSentence(approval: Approval): string {
  const lines = Object.entries(approval.documents).map(([kind, one]) =>
    documentLine(kind, one),
  );
  return lines.length > 0 ? lines.join(" and ") : "No document";
}

// --- the run report -----------------------------------------------------------------------------

const EVENTS: Record<string, string> = {
  created: "Application started",
  waiting: "Waiting for the documents",
  lease: "Browser ready",
  filled: "Form filled",
  saved_answer_used: "Saved answer reused",
  decision: "Your approval checked",
  click: "Submit clicked",
  cancelled: "Cancelled",
  rehearsed: "Filled, not sent",
  refused: "Refused",
  retry: "Back to your approval",
  person_confirmed: "You confirmed it was submitted",
  kill_switch: "Submissions switched off, nothing sent",
  submit_stopped: "Submit stopped before the click",
  screenshot_failed: "A screenshot could not be taken",
  ended: "Run ended",
  back_to_auto:
    "Back to sending by itself: the document check that stopped it is gone",
  kept_for_approval:
    "Kept for your approval: it cannot send by itself any more",
  agent_full_auto:
    "Handed to the assistant, which fills the form for Full auto",
  assistant_kept:
    "Left for you: the assistant does not send this one by itself",
};

export function eventLine(event: ApplicationEvent): string {
  if (event.kind === "screenshot") {
    return event.data.kind === "after"
      ? "Screenshot after the click"
      : "Screenshot before the click";
  }
  const known = EVENTS[event.kind];
  if (known) return known;
  const words = event.kind.replace(/_/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** From the start to the submission, or to the last change, as "1 min 12 s". */
export function durationText(application: Application): string | null {
  const start = Date.parse(application.created_at);
  const end = Date.parse(application.submitted_at ?? application.updated_at);
  if (Number.isNaN(start) || Number.isNaN(end) || end < start) return null;
  const seconds = Math.round((end - start) / 1000);
  if (seconds < 60) return `${seconds} s`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes} min ${seconds % 60} s`;
  return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

/** The newest screenshot of a kind (the api lists them oldest first). */
export function lastShot(approval: Approval | undefined, kind: string) {
  const shots = (approval?.screenshots ?? []).filter((s) => s.kind === kind);
  return shots[shots.length - 1];
}
