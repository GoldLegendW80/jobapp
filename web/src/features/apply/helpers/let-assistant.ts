/**
 * "Let the assistant apply" (apply A37, issue #963): the words, and when the page offers it. The
 * api decides (`offers_assistant`: a Review first application left on `submit_not_designated`
 * whose fill put nothing in the form); the page matches nothing itself. No dashes as separators.
 */
import type { Application } from "../api/apply-api";

export const LET_ASSISTANT = "Let the assistant apply";

/** What the click does, in one sentence beside the button. */
export const LET_ASSISTANT_SENTENCE =
  "The assistant opens the offer, asks you to sign in if the site needs it, fills the form and shows you the list to confirm, and nothing is sent before you do.";

/** Whether the application offers it: the api's own word, false until it is read. */
export const offersAssistant = (
  run: Pick<Application, "offers_assistant"> | null | undefined,
) => run?.offers_assistant === true;
