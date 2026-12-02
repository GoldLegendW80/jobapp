import { Button } from "@/components/ui/button";
import { LetAssistantButton } from "@/components/shared/apply/let-assistant-button";

import type { CancelKind } from "@/features/apply/helpers/apply-section-rules";
import type { Phase } from "@/features/apply/helpers/apply-state";
import type { DecisionKind } from "@/features/apply/helpers/decisions";
import { RESUME } from "@/features/apply/helpers/agent-wait";
import {
  NOT_SENT_RETRY,
  NOT_SENT_STOP,
} from "@/features/apply/helpers/send-case";

/**
 * The decisions after a click the app could not confirm, and the others that ask first. When the
 * assistant reported that it sent nothing, or waited before it filled anything (`nothingSent`,
 * A30), "It was not sent, try again" comes first in one click (`onDecide`), then "It was sent"
 * and "It was not sent, stop here"; else "It was sent", "It was not sent" and Try again (unless
 * a question asked after the send stands in for it). After a refusal, Try again; once the
 * assistant stopped waiting for the person, Try again (`askRetry`, A25); Cancel application at
 * any moment before an end (`cancelKind`, A24). "Let the assistant apply" comes first when the api
 * offers it (`offersAssistant`, A37). A stop at a sign in or an account page nobody came
 * to (`resume`, A36) reads Resume on the retry of its state, first and primary, the others after
 * it; with `atWall` the one click of A30 is that Resume.
 */
export function DecisionButtons({
  phase,
  busy,
  questionAfterSend,
  retryKind,
  askRetry = null,
  nothingSent = false,
  offersAssistant = false,
  resume = false,
  atWall = false,
  cancelKind,
  onAsk,
  onDecide,
}: {
  phase: Phase;
  busy: boolean;
  questionAfterSend: boolean;
  retryKind: DecisionKind;
  askRetry?: DecisionKind | null;
  nothingSent?: boolean;
  offersAssistant?: boolean;
  resume?: boolean;
  atWall?: boolean;
  cancelKind: CancelKind | null;
  onAsk: (kind: DecisionKind) => void;
  onDecide?: (kind: "notSentRetry" | "assistant") => void;
}) {
  const first = phase === "unknown" && nothingSent && !questionAfterSend;
  const resumeFirst =
    phase === "unknown" && resume && !first && !questionAfterSend;
  const resumeButton = (kind: DecisionKind) => (
    <Button
      className="w-full @sm:w-fit"
      disabled={busy}
      onClick={() => {
        onAsk(kind);
      }}
    >
      {RESUME}
    </Button>
  );
  const sent =
    phase === "unknown" ? (
      <Button
        variant={first || resumeFirst ? "outline" : "default"}
        className="w-full @sm:w-fit"
        disabled={busy}
        onClick={() => {
          onAsk("submitted");
        }}
      >
        It was sent
      </Button>
    ) : null;
  return (
    <>
      {offersAssistant ? (
        <LetAssistantButton
          busy={busy}
          onClick={() => {
            onDecide?.("assistant");
          }}
        />
      ) : null}
      {first ? (
        <Button
          className="w-full @sm:w-fit"
          disabled={busy}
          onClick={() => {
            onDecide?.("notSentRetry");
          }}
        >
          {atWall ? RESUME : NOT_SENT_RETRY}
        </Button>
      ) : null}
      {resumeFirst ? resumeButton(retryKind) : null}
      {sent}
      {cancelKind === "notSent" ? (
        <Button
          variant="outline"
          className="w-full @sm:w-fit"
          disabled={busy}
          onClick={() => {
            onAsk("notSent");
          }}
        >
          {first ? NOT_SENT_STOP : "It was not sent"}
        </Button>
      ) : null}
      {phase === "unknown" && !questionAfterSend && !first && !resume ? (
        <Button
          variant="outline"
          className="w-full @sm:w-fit"
          disabled={busy}
          onClick={() => {
            onAsk(retryKind);
          }}
        >
          Try again
        </Button>
      ) : null}
      {askRetry && resume ? resumeButton(askRetry) : null}
      {phase === "refused" || (askRetry && !resume) ? (
        <Button
          className="w-full @sm:w-fit"
          disabled={busy}
          onClick={() => {
            onAsk(askRetry ?? "retry");
          }}
        >
          Try again
        </Button>
      ) : null}
      {cancelKind === "cancel" || cancelKind === "cancelAfterSend" ? (
        <Button
          variant="outline"
          className="w-full @sm:w-fit"
          disabled={busy}
          onClick={() => {
            onAsk(cancelKind);
          }}
        >
          Cancel application
        </Button>
      ) : null}
    </>
  );
}
