import { TriangleAlert } from "lucide-react";
import { useId, useRef } from "react";
import { Link } from "react-router";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { StatusPill } from "@/components/blocks/status-pill";
import {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { LaterHandoffBanner } from "@/components/shared/browser/later-handoff-banner";
import { cn } from "@/lib/utils";

import type { QueueItem } from "../api/queue-api";
import { useQueueCardActions } from "../api/use-queue-card-actions";
import { useQueueCardAnswers } from "../api/use-queue-card-answers";
import { statusLine } from "../helpers/apply-state";
import { DECISIONS } from "../helpers/decisions";
import { stageOf } from "../helpers/queue-groups";
import {
  cancelAsk,
  isHeld,
  isReviewable,
  leftLine,
  reasonLine,
} from "../helpers/queue-state";
import { ApproveDialog } from "@/components/shared/apply/approve-dialog";
import { ConfirmDialog } from "@/components/shared/apply/confirm-dialog";
import { HeldCountdown } from "@/components/shared/apply/held-countdown";
import { FillHandoff } from "@/components/shared/apply/live-view-slot";
import { AgentWait } from "@/components/shared/apply/agent-wait";
import { useAgentWait } from "../api/use-agent-wait";
import { offersAssistant } from "../helpers/let-assistant";
import {
  assistantWorks,
  isAsk,
  resumeLine,
  showsAsk,
  wallStopOf,
} from "../helpers/agent-wait";
import {
  nothingSent,
  sawLine,
  STILL_ASKS,
  waitedAtWall,
} from "../helpers/send-case";
import {
  askRetryOf,
  resumeKindOf,
  retryKindOf,
} from "../helpers/apply-section-rules";
import { QueueCardActions } from "./queue-card/queue-card-actions";
import { QueueCardAnswers } from "./queue-card/queue-card-answers";
import { QueueCardDocuments } from "./queue-card/queue-card-documents";
import { RejectDialog } from "./queue-card/reject-dialog";
import { RehearsalQuestion } from "./rehearsal-question";
import { SameCompany } from "@/components/shared/apply/same-company";
import { ShotView } from "@/components/shared/apply/shot-view";

/**
 * One application of the review queue (SPEC-apply.md, "Frontend", `/applications`): the posting
 * with its stage in a pill, the sentence of what happened, why it came back, then on wide screens the documents with their
 * check, what is left and the form before the click on one side, and the answers to read and
 * correct on the other, then its actions, the primary first. Approve goes through the same
 * gate route and confirmation as the posting's Apply section, with the hash of the form shown
 * here; Reject asks first and can also skip the posting. A Full auto item in its hold shows the
 * countdown with Cancel (`offset`: the server's clock minus the page's), and a rehearsal asks
 * "Does this look right?" over its answers, read only. After the click, an item the app could
 * not confirm or the site refused offers "It was sent" and "Try again" with the posting
 * page's confirmations and calls; when the assistant reported that it sent nothing, or waited
 * before it filled anything, what it saw, why the app still asks and "It was not sent, try
 * again" first, in one click (A30). `onLeave` is called when the card is gone after a Reject, a
 * Cancel or an "It was sent" of its own. `select`: the box to relaunch it with others (A40).
 */
export function QueueCard({
  item,
  onLeave,
  offset = 0,
  onUnsavedChange,
  select,
}: {
  item: QueueItem;
  onLeave: () => void;
  offset?: number;
  select?: {
    checked: boolean;
    disabled: boolean;
    onChange: (on: boolean) => void;
  };
  /** How many answers of this card are typed and not saved: Approve all ready leaves it out. */
  onUnsavedChange?: (id: string, count: number) => void;
}) {
  const titleId = useId();
  const article = useRef<HTMLElement>(null);
  const reviewable = isReviewable(item);
  const rehearsal = item.rehearsal === true;
  // Behind a sign in wall the answers wait for the fill after the sign in, which replaces them.
  const signingIn = item.state === "needs_person" && item.needs === "signin";
  // A20: the list of what the agent filled and its Confirm are on the job page.
  const agentList = item.review_agent === true;
  const withAnswers = (reviewable || rehearsal) && !signingIn && !agentList;
  // A25: the apply agent's ask and chat; after an unconfirmed send, what the assistant said.
  const asking = showsAsk(item);
  const works = assistantWorks(item, agentList);
  const detail = useAgentWait(item, works).detail.data;
  const ask = isAsk(detail?.question) ? detail?.question : null;
  // A30: the case is the item's; the assistant's own words, the detail's.
  const first = nothingSent(item);
  const summary = detail?.id === item.id ? detail.summary : null;
  // A36: nobody came to a sign in or an account page: the sentence naming the site, and Resume.
  const stop =
    detail?.id === item.id ? wallStopOf(item, ask, detail.chat) : null;
  const asked = askRetryOf(item, ask);
  const retryKind = asked ?? (stop ? retryKindOf(detail) : "retry");

  const answers = useQueueCardAnswers(item, withAnswers, onUnsavedChange);
  const { approval, approvalQuery } = answers;
  const act = useQueueCardActions(item, {
    article,
    onLeave,
    onStaleForm: () => {
      answers.setOpen(true);
    },
  });
  const reason = reasonLine(item.reason);
  const left = leftLine(item);
  // The answers, and a rehearsal's question about them, take the wide column beside the facts.
  const aside = withAnswers || rehearsal;
  const stage = stageOf(item);

  return (
    <article ref={article} aria-labelledby={titleId}>
      <Card className="gap-5">
        <CardHeader className="gap-1">
          <CardTitle className={select ? "flex items-start gap-3" : undefined}>
            {select ? (
              <Checkbox
                className="mt-1"
                aria-label={`Select ${item.title} to relaunch`}
                checked={select.checked}
                disabled={select.disabled}
                onCheckedChange={(on) => {
                  select.onChange(on === true);
                }}
              />
            ) : null}
            <h3
              id={titleId}
              tabIndex={-1}
              data-queue-card-title
              className="leading-snug outline-none"
            >
              {/* The button "Check what the assistant filled" opens the posting then. */}
              {item.state === "ready" && agentList ? (
                item.title
              ) : (
                <Link
                  to={`/jobs/${item.posting_id}`}
                  className="rounded-sm underline-offset-4 hover:underline"
                >
                  {item.title}
                </Link>
              )}
            </h3>
          </CardTitle>
          <CardDescription>{item.company}</CardDescription>
          <CardAction>
            <StatusPill tone={stage.tone}>{stage.text}</StatusPill>
          </CardAction>
        </CardHeader>

        <CardContent className="@container flex flex-col gap-4">
          <p className="text-[15px] font-medium">
            {sawLine(item, summary) ??
              (stop ? resumeLine(stop) : statusLine(item, agentList))}
          </p>
          {asking || works ? (
            <AgentWait application={item} works={works} />
          ) : null}
          {first ? <p className="text-sm">{STILL_ASKS}</p> : null}
          <SameCompany sentences={item.same_company} />
          {item.state === "filling" && item.mode !== "manual" ? (
            <FillHandoff applicationId={item.id} />
          ) : null}
          {item.mode === "manual" ? (
            <p className="text-sm">
              Open the posting to reopen your browser, record that you submitted
              it or close this application.
            </p>
          ) : null}
          {signingIn ? (
            <LaterHandoffBanner
              module="application"
              refId={item.id}
              address={item.form_url}
            />
          ) : null}
          {reason ? (
            <Alert variant="warning">
              <TriangleAlert aria-hidden="true" />
              <AlertDescription className="text-foreground">
                <p>
                  <span className="font-medium">Why it came back:</span>{" "}
                  {reason}
                </p>
              </AlertDescription>
            </Alert>
          ) : null}
          {act.notice ? (
            <Alert variant="destructive">
              <AlertDescription>{act.notice}</AlertDescription>
            </Alert>
          ) : null}

          <div
            className={cn(
              "grid gap-4",
              aside && "@3xl:grid-cols-[minmax(0,20rem)_minmax(0,1fr)]",
            )}
          >
            <div
              className={cn(
                "flex min-w-0 flex-col gap-4",
                !aside && "max-w-sm",
              )}
            >
              <QueueCardDocuments item={item} />
              {left && !signingIn ? (
                <p className="text-sm font-medium">{left}</p>
              ) : null}
              {isHeld(item) && item.hold_until ? (
                <HeldCountdown
                  applicationId={item.id}
                  until={item.hold_until}
                  offset={offset}
                />
              ) : null}
              {item.shot_id ? (
                <ShotView
                  applicationId={item.id}
                  shotId={item.shot_id}
                  caption="The form before the click"
                />
              ) : null}
            </div>
            {aside ? (
              <div className="flex min-w-0 flex-col gap-4">
                {rehearsal ? (
                  <RehearsalQuestion
                    applicationId={item.id}
                    onLeave={act.markLeaving}
                  />
                ) : null}
                {withAnswers ? (
                  <QueueCardAnswers
                    applicationId={item.id}
                    open={answers.open}
                    onOpenChange={answers.setOpen}
                    approval={approval}
                    loadError={approvalQuery.error}
                    onRetry={() => void approvalQuery.refetch()}
                    editable={reviewable}
                    saving={act.save.isPending}
                    onSave={act.saveOne}
                    onDirtyChange={answers.setUnsaved}
                  />
                ) : null}
              </div>
            ) : null}
          </div>
        </CardContent>

        <CardFooter className="flex-col items-stretch gap-2 sm:flex-row sm:flex-wrap sm:items-start">
          <QueueCardActions
            item={item}
            reviewable={reviewable}
            agentList={agentList}
            approval={approval}
            approvalFetching={approvalQuery.isFetching}
            busy={act.busy}
            unsaved={answers.unsaved}
            onApprove={() => {
              act.setConfirming(true);
            }}
            onReject={() => {
              act.setRejecting(true);
            }}
            onCancel={() => {
              act.setCancelling(true);
            }}
            onAsk={act.setAsking}
            retryKind={asked && stop ? resumeKindOf(asked) : retryKind}
            nothingSent={first}
            offersAssistant={offersAssistant(item)}
            resume={stop !== null}
            atWall={waitedAtWall(item)}
            onDecide={act.decision.mutate}
          />
        </CardFooter>

        {approval && item.state === "ready" && reviewable ? (
          <ApproveDialog
            open={act.confirming}
            onOpenChange={act.setConfirming}
            company={item.company}
            role={item.title}
            approval={approval}
            pending={act.approve.isPending}
            onCloseAutoFocus={act.focusAfterApprove}
            onConfirm={(acknowledged = []) => {
              act.approve.mutate({ current: approval, acknowledged });
            }}
          />
        ) : null}
        {act.rejecting ? (
          <RejectDialog
            company={item.company}
            role={item.title}
            maybeSent={item.stepped === true}
            pending={act.reject.isPending}
            onCancel={() => {
              act.setRejecting(false);
            }}
            onConfirm={(skip) => {
              act.reject.mutate(skip);
            }}
          />
        ) : null}
        <ConfirmDialog
          ask={act.asking ? DECISIONS[act.asking] : null}
          pending={act.decision.isPending}
          onCancel={() => {
            act.setAsking(null);
          }}
          onConfirm={() => {
            if (act.asking) act.decision.mutate(act.asking);
          }}
        />
        <ConfirmDialog
          ask={
            act.cancelling ? cancelAsk(item, ask?.after_send === true) : null
          }
          pending={act.cancel.isPending}
          onCancel={() => {
            act.setCancelling(false);
          }}
          onConfirm={() => {
            act.cancel.mutate();
          }}
        />
      </Card>
    </article>
  );
}
