import { Check } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { cn } from "@/lib/utils";
import { WORDING } from "@/lib/wording";

import {
  STEP_IDS,
  STEP_NAMES,
  type StepId,
} from "@/features/onboarding/helpers/steps";

/** The bar above the step, at every width: its value is the step, 1 to 10. */
export function WizardBar({ current }: { current: number }) {
  const name = STEP_NAMES[STEP_IDS[current] ?? "profile"];
  return (
    <Progress
      value={((current + 1) / STEP_IDS.length) * 100}
      aria-label={WORDING.wizardProgress}
      aria-valuemin={1}
      aria-valuemax={STEP_IDS.length}
      aria-valuenow={current + 1}
      aria-valuetext={`Step ${current + 1} of ${STEP_IDS.length}: ${name}`}
      className="h-2 *:data-[slot=progress-indicator]:motion-reduce:transition-none"
    />
  );
}

/** Focus on the dark: a yellow ring, with a dark gap so it shows on the yellow pill too. */
const FOCUS =
  "outline-none focus-visible:ring-2 focus-visible:ring-sidebar-ring focus-visible:ring-offset-2 focus-visible:ring-offset-sidebar";

/**
 * The ten names in the dark column of a wide screen, as the shell's navigation looks: the
 * current one a yellow pill, a step already passed checked and opening it. A phone has no
 * column: the card's heading says "Step N of 10: Name" over the bar, and Back and the summary's
 * Change open the steps passed.
 */
export function WizardSteps({
  current,
  reachable,
  onOpen,
}: {
  current: number;
  reachable: readonly StepId[];
  onOpen: (step: StepId) => void;
}) {
  return (
    <nav aria-label={WORDING.progress} className="flex flex-col gap-1">
      <span
        aria-hidden="true"
        className="px-3 py-1 text-[11px] font-medium tracking-[0.1em] text-sidebar-muted-foreground uppercase"
      >
        Setup, step {current + 1} of {STEP_IDS.length}
      </span>
      <ol className="flex flex-col gap-1" data-testid="welcome-step-names">
        {STEP_IDS.map((step, at) => {
          const open = at === current;
          const passed = at < current || reachable.includes(step);
          const canOpen = !open && passed;
          const mark = (
            <span
              aria-hidden="true"
              className={cn(
                "grid size-5 shrink-0 place-items-center rounded-full border border-sidebar-border text-[0.625rem] tabular-nums",
                open && "border-sidebar-accent-foreground",
              )}
            >
              {!open && passed ? <Check className="size-3" /> : at + 1}
            </span>
          );
          const row = cn(
            "flex min-h-10 w-full items-center gap-3 rounded-lg px-3 text-left text-sm leading-5",
            FOCUS,
          );
          return (
            <li key={step} className="flex">
              {canOpen ? (
                <Button
                  type="button"
                  variant="ghost"
                  className={cn(
                    row,
                    "h-auto justify-start font-normal text-sidebar-foreground hover:bg-sidebar-muted hover:text-sidebar-foreground dark:hover:bg-sidebar-muted",
                  )}
                  onClick={() => {
                    onOpen(step);
                  }}
                >
                  {mark}
                  {STEP_NAMES[step]}
                </Button>
              ) : (
                <span
                  aria-current={open ? "step" : undefined}
                  className={cn(
                    row,
                    open
                      ? "bg-sidebar-accent font-medium text-sidebar-accent-foreground"
                      : "text-sidebar-muted-foreground",
                  )}
                >
                  {mark}
                  {STEP_NAMES[step]}
                </span>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
