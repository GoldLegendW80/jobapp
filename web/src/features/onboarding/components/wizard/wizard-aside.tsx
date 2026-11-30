import { useId } from "react";

import { Card, CardContent } from "@/components/ui/card";
import { STEP_IDS, STEP_NAMES } from "@/features/onboarding/helpers/steps";
import { STEP_PURPOSE } from "@/features/onboarding/helpers/words";
import { plural } from "@/features/jobs/helpers/selection";

/**
 * Beside the open step on a wide screen: how many steps are left and what the next one is for, so
 * the width holds what comes after the card, not an empty area. The last step says what Start
 * does.
 */
export function WizardAside({ index }: { index: number }) {
  const id = useId();
  const next = STEP_IDS[index + 1];
  const left = STEP_IDS.length - 1 - index;
  return (
    <aside aria-labelledby={id} className="hidden @5xl:block">
      <Card className="sticky top-6 gap-0 py-0">
        <CardContent className="flex flex-col gap-3 p-[1.375rem]">
          <h2 id={id} className="text-lg font-semibold tracking-tight">
            {next ? "Up next" : "Last step"}
          </h2>
          {next ? (
            <>
              <p className="text-sm text-muted-foreground">
                {plural(left, "step")} left after this one.
              </p>
              <div className="flex flex-col gap-1">
                <p className="text-[15px] font-semibold">{STEP_NAMES[next]}</p>
                <p className="text-sm text-muted-foreground">
                  {STEP_PURPOSE[next]}
                </p>
              </div>
            </>
          ) : (
            <p className="text-sm text-muted-foreground">
              Start ends the setup and starts your first search.
            </p>
          )}
        </CardContent>
      </Card>
    </aside>
  );
}
