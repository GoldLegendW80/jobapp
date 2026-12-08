import { CircleAlert } from "lucide-react";
import { useId, useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Spinner } from "@/components/ui/spinner";
import { useJob } from "@/features/jobs/api/use-job";
import { describeError } from "@/lib/api";

import type { Relaunched, RelaunchMode } from "../api/relaunch-api";
import { useRelaunch } from "../api/use-relaunch";
import {
  batchLine,
  defaultMode,
  endWord,
  MODES,
  refusedDetail,
  relaunchLabel,
  summaryLine,
  UNKNOWN_LINE,
  type Relaunchable,
} from "../helpers/relaunch-state";

/** What stands for a posting whose names are not read yet, or are gone. */
const nameOf = (title: string | null, company: string | null) =>
  title === null
    ? "A posting"
    : company === null
      ? title
      : `${title}, ${company}`;

/**
 * Relaunch the selected applications (apply A40, owner 2026-12-07): one confirmation lists every
 * application selected when it opened (its posting, its company, its last end in words, and for
 * one that may have been sent, that the assistant looks for the earlier send first), offers the
 * mode of the new ones (One click Apply or Review first, the person's Application settings
 * first), and says how long a large batch may take. Nothing starts before "Relaunch N", the
 * person's click for exactly those listed (CLAUDE.md rule 4); the dialog then says what started
 * and what was refused with its sentence. `onRelaunched` clears the selection once answered.
 */
export function RelaunchDialog({
  picked,
  reviewBeforeSend,
  onClose,
  onRelaunched,
}: {
  /** The applications as they were when the dialog opened; null while it is closed. */
  picked: readonly Relaunchable[] | null;
  reviewBeforeSend: boolean | undefined;
  onClose: () => void;
  onRelaunched: () => void;
}) {
  return (
    <AlertDialog
      open={picked !== null}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <AlertDialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-lg">
        {picked ? (
          <Confirmation
            // A new opening starts from the person's settings again, never an older choice.
            key={picked.map((one) => one.application.id).join(",")}
            picked={picked}
            first={defaultMode(reviewBeforeSend)}
            onClose={onClose}
            onRelaunched={onRelaunched}
          />
        ) : null}
      </AlertDialogContent>
    </AlertDialog>
  );
}

function Confirmation({
  picked,
  first,
  onClose,
  onRelaunched,
}: {
  picked: readonly Relaunchable[];
  first: RelaunchMode;
  onClose: () => void;
  onRelaunched: () => void;
}) {
  const modeId = useId();
  const [mode, setMode] = useState<RelaunchMode>(first);
  const [notice, setNotice] = useState<string | null>(null);
  const [done, setDone] = useState<Relaunched | null>(null);
  const relaunch = useRelaunch(
    (ids) =>
      picked
        .filter((one) => ids.includes(one.application.id))
        .map((one) => one.application.posting_id),
    {
      onSuccess: (answer) => {
        setDone(answer);
        onRelaunched();
      },
      onError: (error) => {
        // Some may have started before the answer was lost: the page shows what did.
        setNotice(
          `The click could not be confirmed. ${describeError(error)} The page shows what started.`,
        );
      },
    },
  );
  const close = () => {
    if (!relaunch.isPending) onClose();
  };
  const count = picked.length;
  const anyNew = picked.some(
    (one) => one.application.state !== "submit_unknown",
  );
  const batch = batchLine(count);

  if (done)
    return (
      <>
        <AlertDialogHeader>
          <AlertDialogTitle>
            {done.started > 0 ? "Relaunched" : "Nothing was relaunched"}
          </AlertDialogTitle>
          <AlertDialogDescription>
            {done.started > 0
              ? "Each one is under way on this page."
              : "Each one is listed below with its reason."}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <div role="status" className="flex flex-col gap-2 text-sm">
          <p className="font-medium">{summaryLine(done)}</p>
          <RefusedList done={done} picked={picked} />
        </div>
        <AlertDialogFooter>
          <Button onClick={onClose}>Close</Button>
        </AlertDialogFooter>
      </>
    );

  return (
    <>
      <AlertDialogHeader>
        <AlertDialogTitle>{relaunchLabel(count)}?</AlertDialogTitle>
        <AlertDialogDescription>
          Nothing starts before you confirm. Those that failed, were not sent or
          were cancelled start again as new applications; the old ones stay in
          your history.
        </AlertDialogDescription>
      </AlertDialogHeader>
      {anyNew ? (
        <fieldset className="flex flex-col gap-2 text-sm">
          <legend id={modeId} className="mb-2 font-medium">
            How the new ones apply
          </legend>
          <RadioGroup
            aria-labelledby={modeId}
            value={mode}
            onValueChange={(next) => {
              if (next === "direct" || next === "review") setMode(next);
            }}
            disabled={relaunch.isPending}
          >
            {(["direct", "review"] as const).map((value) => (
              <div key={value} className="flex items-start gap-2">
                <RadioGroupItem
                  value={value}
                  id={`${modeId}-${value}`}
                  className="mt-0.5"
                />
                <Label
                  htmlFor={`${modeId}-${value}`}
                  className="flex flex-col items-start gap-0.5 font-normal"
                >
                  <span className="font-medium">{MODES[value].label}</span>
                  <span className="text-muted-foreground">
                    {MODES[value].does}
                  </span>
                </Label>
              </div>
            ))}
          </RadioGroup>
        </fieldset>
      ) : null}
      <ul
        aria-label="Applications to relaunch"
        className="flex flex-col divide-y rounded-lg border text-sm"
      >
        {picked.map((one) => (
          <PickedRow key={one.application.id} one={one} />
        ))}
      </ul>
      {batch ? <p className="text-sm text-muted-foreground">{batch}</p> : null}
      {notice ? (
        <Alert variant="destructive">
          <CircleAlert aria-hidden="true" />
          <AlertDescription>{notice}</AlertDescription>
        </Alert>
      ) : null}
      <AlertDialogFooter>
        <AlertDialogCancel disabled={relaunch.isPending} onClick={close}>
          Cancel
        </AlertDialogCancel>
        <Button
          disabled={relaunch.isPending}
          aria-busy={relaunch.isPending}
          onClick={() => {
            setNotice(null);
            relaunch.mutate({
              ids: picked.map((one) => one.application.id),
              mode,
            });
          }}
        >
          {relaunch.isPending ? (
            <Spinner aria-hidden="true" role={undefined} />
          ) : null}
          Relaunch {count}
        </Button>
      </AlertDialogFooter>
    </>
  );
}

/** Its posting's names: the queue's items carry them; an ended one reads its posting. */
function useNames(one: Relaunchable) {
  const job = useJob(one.application.posting_id, {
    enabled: one.title === null,
  });
  return {
    title: one.title ?? job.data?.title ?? null,
    company: one.company ?? job.data?.company ?? null,
    gone: job.isError,
  };
}

/** One application listed: its posting and company, its last end, and the earlier send's line. */
function PickedRow({ one }: { one: Relaunchable }) {
  const { application } = one;
  const { title, company, gone } = useNames(one);
  return (
    <li className="flex min-w-0 flex-col gap-0.5 p-3">
      <span className="font-medium [overflow-wrap:anywhere]">
        {title ??
          (gone ? "A posting no longer in your list" : "Reading the posting")}
      </span>
      {company ? (
        <span className="text-muted-foreground">{company}</span>
      ) : null}
      <span>{endWord(application)}</span>
      {application.state === "submit_unknown" ? (
        <span className="text-muted-foreground">{UNKNOWN_LINE}</span>
      ) : null}
    </li>
  );
}

/** Each application refused, named as the confirmation listed it, with its sentence. */
function RefusedList({
  done,
  picked,
}: {
  done: Relaunched;
  picked: readonly Relaunchable[];
}) {
  const refused = done.results.filter((result) => !result.started);
  if (refused.length === 0) return null;
  const listed = new Map(picked.map((one) => [one.application.id, one]));
  return (
    <ul aria-label="Not relaunched" className="flex flex-col gap-1">
      {refused.map((result) => {
        const one = listed.get(result.application_id);
        return (
          <li key={result.application_id} className="[overflow-wrap:anywhere]">
            {one ? <RefusedName one={one} /> : "An application"}
            {`: ${refusedDetail(result)}`}
          </li>
        );
      })}
    </ul>
  );
}

function RefusedName({ one }: { one: Relaunchable }) {
  const { title, company } = useNames(one);
  return nameOf(title, company);
}
