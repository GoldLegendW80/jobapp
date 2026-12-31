import { ArrowLeft, ArrowRight } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { WORDING } from "@/lib/wording";

import type { Wizard } from "@/features/onboarding/api/use-wizard";
import { ESSENTIAL, STEP_IDS } from "@/features/onboarding/helpers/steps";
import { NEEDS_KEY } from "@/features/onboarding/helpers/words";

/** The bar under the step, kept in view, its main action first: Next, or Start on the summary,
 * then "Skip this step" (not on the essential steps), and Back at the end. `hold`: a step at work
 * (Building your profile) keeps Next waiting; Skip still goes on. On Model access, Next waits for
 * a saved credential and says so. A phone has no tab bar here, so the bar itself keeps clear of the
 * home indicator; on a wide screen the frame does (`frame-inset`). */
export function WizardNav({ wizard, hold }: { wizard: Wizard; hold: boolean }) {
  const { step, index, busy, waitsForKey } = wizard;
  return (
    <nav
      aria-label={WORDING.wizard}
      className="sticky bottom-(--bottom-bar,0px) flex flex-col gap-2 bg-background pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] sm:pb-3"
    >
      <div className="flex flex-wrap items-center gap-2">
        {step === "summary" ? (
          <Button size="lg" disabled={busy} onClick={wizard.start}>
            {wizard.starting ? <Spinner aria-hidden="true" /> : null}
            {WORDING.start}
          </Button>
        ) : (
          <Button
            size="lg"
            disabled={busy || hold || waitsForKey}
            aria-describedby={waitsForKey ? "welcome-needs-key" : undefined}
            onClick={wizard.next}
          >
            {wizard.saving ? <Spinner aria-hidden="true" /> : null}
            {WORDING.next}
            <ArrowRight aria-hidden="true" />
          </Button>
        )}
        {ESSENTIAL.has(step) ? null : (
          <Button
            size="lg"
            variant="outline"
            disabled={busy}
            onClick={wizard.skip}
          >
            {WORDING.skipThisStep}
          </Button>
        )}
        <Button
          size="lg"
          variant="ghost"
          className="ml-auto"
          disabled={index === 0 || busy}
          onClick={() => {
            wizard.goTo(STEP_IDS[index - 1] ?? "profile");
          }}
        >
          <ArrowLeft aria-hidden="true" />
          {WORDING.back}
        </Button>
      </div>
      {waitsForKey ? (
        <p id="welcome-needs-key" className="text-sm text-muted-foreground">
          {NEEDS_KEY}
        </p>
      ) : null}
    </nav>
  );
}
