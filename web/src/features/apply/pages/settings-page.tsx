import { CircleAlert } from "lucide-react";
import { useId, useState, type FormEvent, type ReactNode } from "react";
import { toast } from "sonner";

import { LoadError } from "@/components/blocks/load-error";
import { LoadingCard } from "@/components/blocks/loading-card";
import { Part, Parts } from "@/components/blocks/parts";
import { PageBody } from "@/components/blocks/page";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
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
import { message } from "@/features/admin/helpers/errors";
import {
  SettingsColumns,
  SettingsFrame,
  SettingsSection,
} from "@/components/shared/profile/settings-frame";
import { useTitle } from "@/hooks/use-title";

import { AnswerBank } from "../components/answer-bank";
import { ApplySettingsSummary } from "../components/apply-settings-summary";
import { CapsEditor } from "../components/caps-editor";
import { FullAutoSection } from "../components/full-auto-settings";
import { ScoreApplySection } from "../components/score-apply-settings";
import { readFit, type ApplySettings } from "../api/settings-api";
import {
  useApplySettings,
  useSaveApplySettings,
} from "../api/use-apply-settings";

/** The parts of the page, one at a time beside their list; the first two need the settings. */
const PARTS = [
  {
    id: "apply",
    label: "How the app applies",
    description: "Apply, a Like, and a combined score.",
  },
  {
    id: "pause",
    label: "Pause and thresholds",
    description: "Stop everything, and the fit to apply from.",
  },
  {
    id: "caps",
    label: "Company caps",
    description: "How many applications per company.",
  },
  {
    id: "answers",
    label: "Saved answers",
    description: "The answers forms reuse.",
  },
];

/**
 * /settings/applications, Settings, Applying (SPEC-apply.md, "Frontend", Settings): the
 * settings at a glance, what Apply does (the review box, issue #738), the mode after a Like
 * (Review first or Full auto, with its Advanced safety ceiling, full-auto-settings.tsx), the pause
 * switch, the three fit thresholds
 * side by side (only "Apply automatically from" is changed here), the company caps and the saved
 * answers; the summary stays on top and the rest is in four parts (`Parts`).
 */
export function ApplicationsSettingsPage() {
  useTitle("Application settings");
  const query = useApplySettings();

  return (
    <SettingsFrame>
      <PageBody fill>
        {query.isPending ? (
          <LoadingCard>Loading your settings</LoadingCard>
        ) : query.isError ? (
          <LoadError query={query}>
            Your settings could not be loaded.
          </LoadError>
        ) : (
          <ApplySettingsSummary settings={query.data} />
        )}
        <Parts
          label="Applying parts"
          parts={query.isSuccess ? PARTS : PARTS.slice(2)}
        >
          {query.isSuccess ? (
            <>
              <Part id="apply">
                <SettingsColumns>
                  <ReviewBeforeSendSection settings={query.data} />
                  <FullAutoSection settings={query.data} />
                  <ScoreApplySection settings={query.data} />
                </SettingsColumns>
              </Part>
              <Part id="pause">
                <SettingsColumns>
                  <PauseSection settings={query.data} />
                  <ThresholdsSection settings={query.data} />
                </SettingsColumns>
              </Part>
            </>
          ) : null}
          <Part id="caps">
            <CapsEditor />
          </Part>
          <Part id="answers">
            <AnswerBank />
          </Part>
        </Parts>
      </PageBody>
    </SettingsFrame>
  );
}

function Problem({ text }: { text: string | null }) {
  if (!text) return null;
  return (
    <Alert variant="destructive">
      <CircleAlert aria-hidden="true" />
      <AlertDescription>{text}</AlertDescription>
    </Alert>
  );
}

/**
 * "Let me review each filled form before it is sent" (issue #738), unticked by default: the job
 * page's Apply then fills the form and sends it; ticked, the fill stops for Approve and submit.
 * Likes follow "After a Like" below, not this box.
 */
function ReviewBeforeSendSection({ settings }: { settings: ApplySettings }) {
  const id = useId();
  const save = useSaveApplySettings();
  const [problem, setProblem] = useState<string | null>(null);
  return (
    <SettingsSection
      title="When you click Apply"
      description="Whether you check each filled form before it is sent."
    >
      <Problem text={problem} />
      <Field orientation="horizontal" className="gap-2">
        <Checkbox
          id={`${id}-box`}
          checked={settings.review_before_send}
          disabled={save.isPending}
          aria-describedby={`${id}-text`}
          onCheckedChange={(checked) => {
            const review = checked === true;
            setProblem(null);
            save.mutate(
              { review_before_send: review },
              {
                onSuccess: () => {
                  toast.success(
                    review
                      ? "You check each filled form before it is sent."
                      : "Apply now fills the form and sends it for you.",
                  );
                },
                onError: (error) => {
                  setProblem(message(error));
                },
              },
            );
          }}
        />
        <FieldContent className="gap-0.5">
          <FieldLabel htmlFor={`${id}-box`}>
            Let me review each filled form before it is sent
          </FieldLabel>
          <FieldDescription id={`${id}-text`}>
            When it is off, Apply fills the form and sends it for you. When it
            is on, you check each filled form and send it yourself.
          </FieldDescription>
        </FieldContent>
      </Field>
    </SettingsSection>
  );
}

function PauseSection({ settings }: { settings: ApplySettings }) {
  const id = useId();
  const save = useSaveApplySettings();
  const [problem, setProblem] = useState<string | null>(null);
  return (
    <SettingsSection
      title="Pause"
      description="One switch that stops every automatic application."
    >
      <Problem text={problem} />
      <Field orientation="horizontal" className="gap-2">
        <Switch
          id={`${id}-switch`}
          checked={settings.paused}
          disabled={save.isPending}
          aria-describedby={`${id}-text`}
          onCheckedChange={(paused) => {
            setProblem(null);
            save.mutate(
              { paused },
              {
                onSuccess: () => {
                  toast.success(
                    paused
                      ? "Automatic applications paused."
                      : "Automatic applications back on.",
                  );
                },
                onError: (error) => {
                  setProblem(message(error));
                },
              },
            );
          }}
        />
        <FieldContent className="gap-0.5">
          <FieldLabel htmlFor={`${id}-switch`}>
            Pause automatic applications
          </FieldLabel>
          <FieldDescription id={`${id}-text`}>
            {settings.paused
              ? "Paused. The app submits nothing for you until you turn this off; your filled forms wait for you."
              : "While paused, the app submits nothing for you: an approval is refused and the form waits for you."}
          </FieldDescription>
        </FieldContent>
      </Field>
    </SettingsSection>
  );
}

/**
 * The two fit thresholds side by side: "Show postings from", set elsewhere and read only here
 * with the way to it, and "Apply automatically from", changed here. Documents are written on a
 * click only since documents D29, so they have no threshold.
 */
function ThresholdsSection({ settings }: { settings: ApplySettings }) {
  return (
    <SettingsSection
      title="Fit thresholds"
      description="Two fit scores, from 0 to 100: what the app shows you, and what it applies to by itself."
      className="@container max-w-none"
    >
      <div className="grid gap-4 @md:grid-cols-2">
        <Threshold title="Show postings from">
          <Score value={settings.show_postings_from} />
          <p className="text-sm text-muted-foreground">
            Discover shows postings from this fit score; the Jobs list shows
            every posting. You set it in the Search tab, as Minimum fit.
          </p>
        </Threshold>
        <MinFit settings={settings} />
      </div>
    </SettingsSection>
  );
}

function Threshold({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="flex min-w-0 flex-col gap-2">
      <h3 id={id} className="text-sm font-medium">
        {title}
      </h3>
      {children}
    </section>
  );
}

function Score({ value }: { value: number | null }) {
  return (
    <p className="text-2xl font-medium tracking-tight tabular-nums">
      {value ?? "Not set"}
    </p>
  );
}

function MinFit({ settings }: { settings: ApplySettings }) {
  const id = useId();
  const save = useSaveApplySettings();
  const [typed, setTyped] = useState(String(settings.min_fit));
  const [problem, setProblem] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const onSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const minFit = readFit(typed);
    if (minFit === null) {
      setProblem("Type a whole number from 0 to 100.");
      document.getElementById(`${id}-input`)?.focus();
      return;
    }
    setProblem(null);
    setFailed(null);
    save.mutate(
      { min_fit: minFit },
      {
        onSuccess: (saved) => {
          setTyped(String(saved.min_fit));
          toast.success("Threshold saved.");
        },
        onError: (error) => {
          setFailed(message(error));
        },
      },
    );
  };
  const unchanged =
    settings.min_fit_chosen && readFit(typed) === settings.min_fit;
  return (
    <Threshold title="Apply automatically from">
      <form
        noValidate
        aria-label="Apply automatically from"
        className="flex flex-col gap-2"
        onSubmit={onSubmit}
      >
        <Problem text={failed} />
        <Field className="gap-2">
          <FieldLabel htmlFor={`${id}-input`} className="sr-only">
            Fit score, 0 to 100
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
              disabled={save.isPending || unchanged}
              aria-busy={save.isPending}
            >
              {save.isPending ? (
                <Spinner aria-hidden="true" role={undefined} />
              ) : null}
              Save threshold
            </Button>
          </div>
          {problem ? (
            <FieldError id={`${id}-problem`}>{problem}</FieldError>
          ) : null}
        </Field>
      </form>
      <p className="text-sm text-muted-foreground">
        Full auto applies only to postings from this fit score.
        {settings.min_fit_chosen
          ? null
          : ` You have not chosen one yet, so ${settings.min_fit} applies.`}
      </p>
    </Threshold>
  );
}
