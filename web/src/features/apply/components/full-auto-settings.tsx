import { CircleAlert } from "lucide-react";
import { useId, useState } from "react";
import { toast } from "sonner";

import { AdvancedSection } from "@/components/blocks/advanced-section";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Field,
  FieldContent,
  FieldDescription,
  FieldLabel,
  FieldLegend,
  FieldSet,
} from "@/components/ui/field";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Spinner } from "@/components/ui/spinner";
import { SettingsSection } from "@/components/shared/profile/settings-frame";
import { message } from "@/features/admin/helpers/errors";

import { fullAutoSentence, waitsForYou } from "../helpers/full-auto-state";
import { type ApplySettings } from "../api/settings-api";
import { useSaveFullAutoSettings } from "../api/use-apply-settings";

/** Full auto and a form no adapter knows (owner, 2026-11-30): the assistant fills it, the Like stays the approval. */
export const UNKNOWN_FORM =
  "A form the app does not know is filled by the assistant, then checked and sent the same way.";

/**
 * "After a Like" (SPEC-apply.md, "Frontend", Settings; tasks/apply/todo.md, A13b): Review first
 * or Full auto. Choosing Full auto first says what a Like then does, with the person's own
 * threshold and company rule; only "Turn on Full auto" turns it on. Review first turns it off at
 * once: items about to be sent wait for the person in the queue. Its Advanced shows the safety
 * ceiling.
 */
export function FullAutoSection({ settings }: { settings: ApplySettings }) {
  const id = useId();
  const save = useSaveFullAutoSettings();
  const [asking, setAsking] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const on = settings.mode_after_like === "full_auto";
  const chosen = asking ? "full_auto" : settings.mode_after_like;

  const change = (mode: "review" | "full_auto") => {
    setProblem(null);
    save.mutate(
      { mode_after_like: mode },
      {
        onSuccess: () => {
          setAsking(false);
          toast.success(
            mode === "full_auto"
              ? "Full auto is on."
              : "Full auto is off. Applications not sent yet wait for you in Applications.",
          );
        },
        onError: (error) => {
          setProblem(message(error));
        },
      },
    );
  };

  return (
    <SettingsSection
      title="After a Like"
      description="What the app does with a posting you like. This concerns Likes only: the Apply button of a posting follows the box above."
    >
      {problem ? (
        <Alert variant="destructive">
          <CircleAlert aria-hidden="true" />
          <AlertDescription>{problem}</AlertDescription>
        </Alert>
      ) : null}
      <FieldSet className="gap-3" disabled={save.isPending}>
        <FieldLegend className="sr-only">Mode after a Like</FieldLegend>
        <RadioGroup
          name={`${id}-mode`}
          value={chosen}
          className="gap-3"
          onValueChange={(value) => {
            if (value === "review") {
              if (asking) setAsking(false);
              else if (on) change("review");
            } else if (value === "full_auto") {
              if (!on) setAsking(true);
            }
          }}
        >
          <Field orientation="horizontal" className="gap-2">
            <RadioGroupItem
              id={`${id}-review`}
              value="review"
              aria-describedby={`${id}-review-text`}
            />
            <FieldContent className="gap-0.5">
              <FieldLabel htmlFor={`${id}-review`}>Review first</FieldLabel>
              <FieldDescription id={`${id}-review-text`}>
                The app fills the form and waits for your approval before it
                submits.
              </FieldDescription>
            </FieldContent>
          </Field>
          <Field orientation="horizontal" className="gap-2">
            <RadioGroupItem
              id={`${id}-full`}
              value="full_auto"
              aria-describedby={`${id}-full-text`}
            />
            <FieldContent className="gap-0.5">
              <FieldLabel htmlFor={`${id}-full`}>Full auto</FieldLabel>
              <FieldDescription id={`${id}-full-text`}>
                Your Like is your approval: the app fills the form, checks it,
                then submits it for you, from your first Like. You can cancel
                until it is sent.
              </FieldDescription>
            </FieldContent>
          </Field>
        </RadioGroup>
      </FieldSet>

      {asking || on ? (
        <section
          aria-label={on ? "Full auto is on" : "Turn on Full auto"}
          className="flex max-w-prose flex-col gap-3 text-sm"
        >
          <p className="font-medium">{fullAutoSentence(settings)}</p>
          <p>{UNKNOWN_FORM}</p>
          <p id={`${id}-waits`}>These wait for you in Applications instead:</p>
          <ul
            aria-labelledby={`${id}-waits`}
            className="flex list-disc flex-col gap-1 pl-5"
          >
            {waitsForYou(settings).map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          <p>
            A company cap you set on this page replaces the one per company rule
            for that company.
          </p>
          {settings.paused ? (
            <p className="text-warning">
              Automatic applications are paused: nothing is submitted until you
              turn the pause off.
            </p>
          ) : null}
          {asking ? (
            <div className="flex flex-col gap-2 sm:flex-row">
              <Button
                className="w-full sm:w-fit"
                disabled={save.isPending}
                aria-busy={save.isPending}
                onClick={() => {
                  change("full_auto");
                }}
              >
                {save.isPending ? (
                  <Spinner aria-hidden="true" role={undefined} />
                ) : null}
                Turn on Full auto
              </Button>
              <Button
                variant="outline"
                className="w-full sm:w-fit"
                disabled={save.isPending}
                onClick={() => {
                  setAsking(false);
                  setProblem(null);
                }}
              >
                Keep Review first
              </Button>
            </div>
          ) : null}
        </section>
      ) : null}
      <CeilingSettings settings={settings} />
    </SettingsSection>
  );
}

/** Advanced: the safety ceiling, read only (raising it is the owner's call). */
function CeilingSettings({ settings }: { settings: ApplySettings }) {
  return (
    <AdvancedSection>
      <dl className="grid max-w-prose gap-3 text-sm">
        <div className="flex flex-col gap-0.5">
          <dt className="font-medium">Safety ceiling</dt>
          <dd className="text-muted-foreground">
            At most {settings.safety_ceiling} submissions a day in Full auto.
            The rest of the day waits for you.
          </dd>
        </div>
      </dl>
    </AdvancedSection>
  );
}
