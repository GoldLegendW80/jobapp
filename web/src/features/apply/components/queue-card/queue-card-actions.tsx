import { Link } from "react-router";

import { LetAssistantButton } from "@/components/shared/apply/let-assistant-button";
import { Button } from "@/components/ui/button";

import type { Approval } from "../../api/apply-api";
import type { QueueItem } from "../../api/queue-api";
import type { AfterClick } from "@/features/apply/api/use-queue-card-actions";
import { RESUME } from "@/features/apply/helpers/agent-wait";
import { blockingFields } from "@/features/apply/helpers/apply-state";
import {
  NOT_SENT_RETRY,
  NOT_SENT_STOP,
} from "@/features/apply/helpers/send-case";
import {
  canCancel,
  canConfirmSubmitted,
  canReject,
  canRetry,
  canSayNotSent,
  needsPostingPage,
} from "@/features/apply/helpers/queue-state";

/**
 * The buttons at the foot of a queue card, each where the item's state offers it, the primary
 * first: Approve and submit (waiting on unsaved or required answers), the agent's list on the job
 * page, Reject, "It was sent", "It was not sent", Try again (`retryKind`), Cancel (at any moment
 * before an end, A24) and Open the posting. When the assistant reported that it sent nothing, or
 * waited before it filled anything (`nothingSent`, A30), "It was not sent, try again" first in
 * one click, "It was sent", then "It was not sent, stop here". "Let the assistant apply" comes
 * first when the api offers it (`offersAssistant`, A37). A stop at a sign in or an account
 * page nobody came to (`resume`, A36) reads Resume on the retry of its state, first and primary;
 * with `atWall` the one click of A30 is that Resume.
 */
export function QueueCardActions({
  item,
  reviewable,
  agentList,
  approval,
  approvalFetching,
  busy,
  unsaved,
  onApprove,
  onReject,
  onCancel,
  onAsk,
  retryKind = "retry",
  nothingSent = false,
  offersAssistant = false,
  resume = false,
  atWall = false,
  onDecide,
}: {
  item: QueueItem;
  reviewable: boolean;
  agentList: boolean;
  approval: Approval | undefined;
  approvalFetching: boolean;
  busy: boolean;
  unsaved: number;
  onApprove: () => void;
  onReject: () => void;
  onCancel: () => void;
  onAsk: (kind: AfterClick) => void;
  retryKind?: AfterClick;
  nothingSent?: boolean;
  offersAssistant?: boolean;
  resume?: boolean;
  atWall?: boolean;
  onDecide?: (kind: "notSentRetry" | "assistant") => void;
}) {
  const blocking = approval ? blockingFields(approval.answers) : [];
  const resumeFirst = resume && canRetry(item) && !nothingSent;
  const resumeButton = (
    <Button
      className="w-full sm:w-fit"
      disabled={busy}
      onClick={() => {
        onAsk(retryKind);
      }}
    >
      {RESUME}
    </Button>
  );
  const sent = canConfirmSubmitted(item) ? (
    <Button
      variant={nothingSent || resumeFirst ? "outline" : "default"}
      className="w-full sm:w-fit"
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
          className="w-full sm:w-fit"
          onClick={() => {
            onDecide?.("assistant");
          }}
        />
      ) : null}
      {item.state === "ready" && agentList ? (
        <Button asChild className="w-full sm:w-fit">
          <Link to={`/jobs/${item.posting_id}`}>
            Check what the assistant filled and confirm
          </Link>
        </Button>
      ) : null}
      {item.state === "ready" && reviewable && !agentList ? (
        <>
          <Button
            className="w-full sm:w-fit"
            disabled={
              busy ||
              !approval ||
              approvalFetching ||
              blocking.length > 0 ||
              unsaved > 0
            }
            onClick={onApprove}
          >
            Approve and submit
          </Button>
          {/* On its own line after the buttons, so it never pushes them apart. */}
          {unsaved > 0 ? (
            <p className="basis-full text-sm text-warning sm:order-last">
              Save your answers first: only saved answers are sent.
            </p>
          ) : blocking.length > 0 ? (
            <p className="basis-full text-sm text-warning sm:order-last">
              Answer {blocking.map((answer) => answer.label).join(", ")} first:
              the form cannot go without it.
            </p>
          ) : null}
        </>
      ) : null}
      {canReject(item) ? (
        <Button
          variant="outline"
          className="w-full sm:w-fit"
          disabled={busy}
          onClick={onReject}
        >
          Reject
        </Button>
      ) : null}
      {nothingSent ? (
        <Button
          className="w-full sm:w-fit"
          disabled={busy}
          onClick={() => {
            onDecide?.("notSentRetry");
          }}
        >
          {atWall ? RESUME : NOT_SENT_RETRY}
        </Button>
      ) : null}
      {resumeFirst ? resumeButton : null}
      {sent}
      {canSayNotSent(item) ? (
        <Button
          variant="outline"
          className="w-full sm:w-fit"
          disabled={busy}
          onClick={() => {
            onAsk("notSent");
          }}
        >
          {nothingSent ? NOT_SENT_STOP : "It was not sent"}
        </Button>
      ) : null}
      {canRetry(item) && !nothingSent && !resume ? (
        <Button
          variant={canConfirmSubmitted(item) ? "outline" : "default"}
          className="w-full sm:w-fit"
          disabled={busy}
          onClick={() => {
            onAsk(retryKind);
          }}
        >
          Try again
        </Button>
      ) : null}
      {canCancel(item) ? (
        <Button
          variant="outline"
          className="w-full sm:w-fit"
          disabled={busy}
          onClick={onCancel}
        >
          Cancel application
        </Button>
      ) : null}
      {needsPostingPage(item) ? (
        <Button asChild variant="outline" className="w-full sm:w-fit">
          <Link to={`/jobs/${item.posting_id}`}>Open the posting</Link>
        </Button>
      ) : null}
    </>
  );
}
