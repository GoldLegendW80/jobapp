import { toast, type ExternalToast } from "sonner";

import { runEndWords, type RunEnd } from "../helpers/run-ends";
import { RunEndDetails } from "./run-end-details";

// Long enough to read a failure's reason and reach a link.
export const RUN_END_TOAST_MS = 20_000;

/** The toast of a run that ended: success, warning (done with a problem), error or plain by its
 * status, one per run id. */
export function showRunEnd(
  run: RunEnd,
  options: Pick<ExternalToast, "toasterId" | "duration"> = {},
) {
  const words = runEndWords(run);
  const id = `run-end:${run.id}`;
  const show =
    run.status === "success"
      ? toast.success
      : run.status === "partial"
        ? toast.warning
        : run.status === "failure"
          ? toast.error
          : toast.message;
  show(words.title, {
    id,
    duration: RUN_END_TOAST_MS,
    ...options,
    description: <RunEndDetails id={id} run={run} words={words} />,
  });
}
