/**
 * What the Full auto pages show, as pure functions: a countdown read on the server's clock, the
 * sentence that says what a Like does once Full auto is on, and the daily summary in words. No
 * dashes as separators.
 */
import type { Summary } from "../api/queue-api";
import { days, type ApplySettings } from "../api/settings-api";

/**
 * How far the server's clock is ahead of the page's, from the server's `now` and the page's
 * time when that answer arrived. 0 when the server sent no time.
 */
export function serverOffset(
  serverNow: string | undefined,
  receivedAt: number,
): number {
  const at = serverNow ? Date.parse(serverNow) : Number.NaN;
  return Number.isFinite(at) && receivedAt > 0 ? at - receivedAt : 0;
}

/** Milliseconds left until `until` at the page's time `pageNow`, on the server's clock. */
export function holdLeft(
  until: string,
  offset: number,
  pageNow: number,
): number {
  const end = Date.parse(until);
  if (!Number.isFinite(end)) return 0;
  return Math.max(0, end - (pageNow + offset));
}

const two = (n: number) => String(n).padStart(2, "0");

/** "14:59", "1:00:00": the time left, rounded up to the second. */
export function clockText(ms: number): string {
  const total = Math.ceil(Math.max(0, ms) / 1000);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = total % 60;
  return hours > 0
    ? `${hours}:${two(minutes)}:${two(seconds)}`
    : `${minutes}:${two(seconds)}`;
}

/** "about 15 minutes": what a screen reader hears, once a minute at most. */
export function spokenLeft(ms: number): string {
  const minutes = Math.ceil(Math.max(0, ms) / 60_000);
  if (minutes <= 1) return "less than a minute";
  if (minutes < 60) return `about ${minutes} minutes`;
  const hours = Math.round(minutes / 60);
  return hours === 1 ? "about 1 hour" : `about ${hours} hours`;
}

/** The sentence of the Full auto card, with the person's own threshold and company days. */
export function fullAutoSentence(settings: ApplySettings): string {
  return (
    `The app will submit applications for you when a posting's fit is at least ${settings.min_fit}, ` +
    `as soon as each form is filled and checked, from your first Like, ` +
    `and never more than one application per company in ${days(settings.company_days)}.`
  );
}

/**
 * What Full auto never submits by itself and sends to the review queue instead, with the
 * person's own threshold, company days and ceiling (api/app/apply/full_auto.py and caps.py).
 */
export function waitsForYou(settings: ApplySettings): string[] {
  return [
    `a posting whose fit is below ${settings.min_fit}`,
    "a question left, a captcha or a sign in",
    "a free text answer the app wrote itself, unless the app's own check of it passed",
    "a term your never apply rules exclude, in the posting's text",
    `a second application to the same company within ${days(settings.company_days)}`,
    `anything past the safety ceiling of ${settings.safety_ceiling} submissions a day`,
  ];
}

/** "1 submitted, 2 being sent, 1 sent to you for review", or null when nothing happened today. */
export function summaryLine(summary: Summary): string | null {
  const reviewed = summary.sent_to_review.reduce((n, one) => n + one.count, 0);
  if (summary.submitted + summary.held + reviewed === 0) return null;
  return [
    `${summary.submitted} submitted`,
    `${summary.held} being sent`,
    `${reviewed} sent to you for review`,
  ].join(", ");
}
