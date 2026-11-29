/**
 * What the person is told about an application the app could not confirm (apply A30, issue #911):
 * the case the api read from what the run recorded (`send_case`, api apply/send_doubt.py), never a
 * sentence matched here. When the assistant reports that nothing was sent, or it waited at a sign
 * in or an account page nobody came to, one sentence says what it saw, one says why the app still
 * asks, and "It was not sent, try again" comes first, in one click. Any other case keeps the
 * status line and the actions of today. No dashes as separators.
 */
import type { Application } from "../api/apply-api";

export const SAID_NOT_SENT = "said_not_sent";
export const WAITED_AT_WALL = "waited_at_wall";

type Read = Pick<Application, "state" | "send_case">;

/** The run recorded that nothing was sent: the one click comes first. */
export const nothingSent = (run: Read | null | undefined) =>
  run?.state === "submit_unknown" &&
  (run.send_case === SAID_NOT_SENT || run.send_case === WAITED_AT_WALL);

/** Why the app still asks, whatever the assistant says. */
export const STILL_ASKS =
  "The app still asks you because a button that can send was clicked, such as the site's own Apply, and on some sites that click alone sends the application.";

export const NOT_SENT_RETRY = "It was not sent, try again";
/** "It was not sent" beside the one click: it ends the application, nothing more. */
export const NOT_SENT_STOP = "It was not sent, stop here";

const WAITED =
  "The assistant stopped at the site's sign in or account page to wait for you, and nobody came in time.";
const SAID = "The assistant says it clicked no send button and sent nothing";
const QUOTE_MAX = 300;

/** The first sentence of the assistant's report, whitespace folded, as Activity quotes it. */
export function firstSentence(text: string | null | undefined): string | null {
  const folded = (text ?? "").split(/\s+/).filter(Boolean).join(" ");
  if (!folded) return null;
  const end = /[.!?](?=\s|$)/.exec(folded);
  const first = end ? folded.slice(0, end.index + 1) : folded;
  return first.length > QUOTE_MAX ? `${first.slice(0, QUOTE_MAX - 1)}…` : first;
}

/** What the assistant saw, in one sentence, for the first case; null for any other. */
export function sawLine(
  run: Read | null | undefined,
  summary?: string | null,
): string | null {
  if (!nothingSent(run)) return null;
  if (run?.send_case === WAITED_AT_WALL) return WAITED;
  const said = firstSentence(summary);
  return said ? `${SAID}: “${said}”` : `${SAID}.`;
}
