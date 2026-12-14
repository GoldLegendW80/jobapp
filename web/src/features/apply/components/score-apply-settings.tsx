import { useId, useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  Field,
  FieldContent,
  FieldDescription,
  FieldError,
  FieldLabel,
} from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { Switch } from "@/components/ui/switch";
import { SettingsSection } from "@/components/shared/profile/settings-frame";
import { message } from "@/features/admin/helpers/errors";

import { readFit, type ApplySettings } from "../api/settings-api";
import { useSaveApplySettings } from "../api/use-apply-settings";

/**
 * "Apply by itself from a combined score of" (apply A48, owner 2026-12-14): off for every account;
 * while on, a posting whose combined score reaches the number gets its documents and is applied
 * to in Full auto, with every guard of Full auto.
 */
export function ScoreApplySection({ settings }: { settings: ApplySettings }) {
  const id = useId();
  const save = useSaveApplySettings();
  const [typed, setTyped] = useState(String(settings.score_apply_from));
  const [savedFrom, setSavedFrom] = useState(settings.score_apply_from);
  // A threshold saved elsewhere (another tab) replaces the one in the box.
  if (settings.score_apply_from !== savedFrom) {
    setSavedFrom(settings.score_apply_from);
    setTyped(String(settings.score_apply_from));
  }
  const [problem, setProblem] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);

  const turn = (on: boolean) => {
    setFailed(null);
    save.mutate(
      { score_apply: on },
      {
        onSuccess: (saved) => {
          toast.success(
            saved.score_apply
              ? `The app applies by itself from a combined score of ${String(saved.score_apply_from)}.`
              : "The app no longer applies by itself from a score.",
          );
        },
        onError: (error) => {
          setFailed(message(error));
        },
      },
    );
  };

  const onSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const from = readFit(typed);
    if (from === null) {
      setProblem("Type a whole number from 0 to 100.");
      document.getElementById(`${id}-input`)?.focus();
      return;
    }
    setProblem(null);
    setFailed(null);
    save.mutate(
      { score_apply_from: from },
      {
        onSuccess: (saved) => {
          setTyped(String(saved.score_apply_from));
          toast.success("Score saved.");
        },
        onError: (error) => {
          setFailed(message(error));
        },
      },
    );
  };

  return (
    <SettingsSection
      title="Apply by itself from a score"
      description="After a search, postings whose combined score reaches your number get their documents and are applied to."
    >
      {failed ? (
        <p role="alert" className="text-sm text-destructive">
          {failed}
        </p>
      ) : null}
      <Field orientation="horizontal" className="gap-2">
        <Switch
          id={`${id}-switch`}
          checked={settings.score_apply}
          disabled={save.isPending}
          aria-describedby={`${id}-text`}
          onCheckedChange={turn}
        />
        <FieldContent className="gap-0.5">
          <FieldLabel htmlFor={`${id}-switch`}>
            Apply by itself from a combined score of {settings.score_apply_from}
          </FieldLabel>
          <FieldDescription id={`${id}-text`}>
            While it is on, that score is your approval, as a Like is in Full
            auto. A posting not rated yet waits for its rating. The guards of
            Full auto stay, and an e-mail application still waits for your Send.
          </FieldDescription>
        </FieldContent>
      </Field>
      <form
        noValidate
        aria-label="Combined score to apply by itself from"
        className="flex flex-wrap items-start gap-2"
        onSubmit={onSubmit}
      >
        <Field className="gap-2">
          <FieldLabel htmlFor={`${id}-input`} className="sr-only">
            Combined score, 0 to 100
          </FieldLabel>
          <div className="flex flex-wrap gap-2">
            <Input
              id={`${id}-input`}
              inputMode="numeric"
              maxLength={3}
              className="w-20"
              value={typed}
              aria-invalid={problem ? true : undefined}
              aria-describedby={problem ? `${id}-problem` : undefined}
              onChange={(event) => {
                setTyped(event.target.value);
              }}
            />
            <Button
              type="submit"
              variant="outline"
              disabled={
                save.isPending || readFit(typed) === settings.score_apply_from
              }
              aria-busy={save.isPending}
            >
              {save.isPending ? (
                <Spinner aria-hidden="true" role={undefined} />
              ) : null}
              Save score
            </Button>
          </div>
          {problem ? (
            <FieldError id={`${id}-problem`}>{problem}</FieldError>
          ) : null}
        </Field>
      </form>
    </SettingsSection>
  );
}
