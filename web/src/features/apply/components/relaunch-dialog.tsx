import { useIsMutating } from "@tanstack/react-query";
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
import { describeError } from "@/lib/api";

import type { Relaunched, RelaunchMode } from "../api/relaunch-api";
import { useApplySettings } from "../api/use-apply-settings";
import {
  relaunchMutationKey,
  useListedPostings,
  useRelaunch,
} from "../api/use-relaunch";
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

/** A listed application and its posting's names, read or not yet. */
interface Listed {
  one: Relaunchable;
  title: string | null;
  company: string | null;
  failed: boolean;
  readAgain: () => void;
}

const nameOf = ({ title, company }: Listed) =>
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
 * person's click for exactly those listed (CLAUDE.md rule 4): it waits until every posting listed
 * is named and, for new ones, until the settings are read. The dialog then says what started and
 * what was refused with its sentence. `onRelaunched` clears the selection once answered.
 */
export function RelaunchDialog({
  picked,
  onClose,
  onRelaunched,
}: {
  /** The applications as they were when the dialog opened; null while it is closed. */
  picked: readonly Relaunchable[] | null;
  onClose: () => void;
  onRelaunched: () => void;
}) {
  const sending = useIsMutating({ mutationKey: relaunchMutationKey }) > 0;
  return (
    <AlertDialog
      open={picked !== null}
      onOpenChange={(open) => {
        // Escape waits for the answer: closing would lose its list of refusals.
        if (!open && !sending) onClose();
      }}
    >
      <AlertDialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-lg">
        {picked ? (
          <Confirmation
            // A new opening starts from the person's settings again, never an older choice.
            key={picked.map((one) => one.application.id).join(",")}
            picked={picked}
            onClose={onClose}
            onRelaunched={onRelaunched}
          />
        ) : null}
      </AlertDialogContent>
    </AlertDialog>
  );
}

/** Each listed application's posting names: the queue's items carry them, an ended one reads them. */
function useNames(picked: readonly Relaunchable[]): Listed[] {
  const reads = useListedPostings(
    picked.map((one) => ({
      postingId: one.application.posting_id,
      read: one.title === null || one.company === null,
    })),
  );
  return picked.map((one, index) => {
    const read = reads[index];
    return {
      one,
      title: one.title ?? read?.data?.title ?? null,
      company: one.company ?? read?.data?.company ?? null,
      failed: read?.isError === true && read.data === undefined,
      readAgain: () => {
        void read?.refetch();
      },
    };
  });
}

function Confirmation({
  picked,
  onClose,
  onRelaunched,
}: {
  picked: readonly Relaunchable[];
  onClose: () => void;
  onRelaunched: () => void;
}) {
  const modeId = useId();
  const settings = useApplySettings();
  const listed = useNames(picked);
  // Untouched, the choice follows the settings once they are read.
  const [chosen, setChosen] = useState<RelaunchMode | null>(null);
  const mode = chosen ?? defaultMode(settings.data?.review_before_send);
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
  const named = listed.every((row) => row.title !== null);
  const modeKnown = !anyNew || (settings.data !== undefined && mode !== null);
  const waits = !named
    ? `Relaunch ${String(count)} waits until every posting above is named.`
    : !modeKnown
      ? `Relaunch ${String(count)} waits until your Application settings are read.`
      : null;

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
          <RefusedList done={done} listed={listed} />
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
          <SettingsLine settings={settings} />
          <RadioGroup
            aria-labelledby={modeId}
            value={mode ?? ""}
            onValueChange={(next) => {
              if (next === "direct" || next === "review") setChosen(next);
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
        {listed.map((row) => (
          <PickedRow key={row.one.application.id} row={row} />
        ))}
      </ul>
      {batch ? <p className="text-sm text-muted-foreground">{batch}</p> : null}
      {notice ? (
        <Alert variant="destructive">
          <CircleAlert aria-hidden="true" />
          <AlertDescription>{notice}</AlertDescription>
        </Alert>
      ) : null}
      {waits ? <p className="text-sm text-muted-foreground">{waits}</p> : null}
      <AlertDialogFooter>
        <AlertDialogCancel disabled={relaunch.isPending} onClick={close}>
          Cancel
        </AlertDialogCancel>
        <Button
          disabled={relaunch.isPending || waits !== null}
          aria-busy={relaunch.isPending}
          onClick={() => {
            setNotice(null);
            relaunch.mutate({
              ids: picked.map((one) => one.application.id),
              // Retries alone take no mode: theirs is the one they ran in.
              mode: mode ?? "review",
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

/** Where the preselected mode comes from while the settings are not read. */
function SettingsLine({
  settings,
}: {
  settings: ReturnType<typeof useApplySettings>;
}) {
  if (settings.data !== undefined) return null;
  if (settings.isError)
    return (
      <p className="flex flex-wrap items-center gap-2 text-muted-foreground">
        Your Application settings could not be read, so no mode is chosen.
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={settings.isFetching}
          onClick={() => {
            void settings.refetch();
          }}
        >
          Read them again
        </Button>
      </p>
    );
  return (
    <p className="text-muted-foreground">Reading your Application settings.</p>
  );
}

/** One application listed: its posting and company, its last end, and the earlier send's line. */
function PickedRow({ row }: { row: Listed }) {
  const { one, title, company, failed } = row;
  const { application } = one;
  return (
    <li className="flex min-w-0 flex-col gap-0.5 p-3">
      <span className="font-medium [overflow-wrap:anywhere]">
        {title ??
          (failed ? "This posting could not be read" : "Reading the posting")}
      </span>
      {company ? (
        <span className="text-muted-foreground">{company}</span>
      ) : null}
      {title === null && failed ? (
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="self-start"
          onClick={row.readAgain}
        >
          Read it again
        </Button>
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
  listed,
}: {
  done: Relaunched;
  listed: readonly Listed[];
}) {
  const refused = done.results.filter((result) => !result.started);
  if (refused.length === 0) return null;
  const byId = new Map(listed.map((row) => [row.one.application.id, row]));
  return (
    <ul aria-label="Not relaunched" className="flex flex-col gap-1">
      {refused.map((result) => {
        const row = byId.get(result.application_id);
        return (
          <li key={result.application_id} className="[overflow-wrap:anywhere]">
            {row ? nameOf(row) : "An application"}
            {`: ${refusedDetail(result)}`}
          </li>
        );
      })}
    </ul>
  );
}
