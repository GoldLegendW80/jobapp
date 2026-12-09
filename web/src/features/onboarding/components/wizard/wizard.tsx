import { useState } from "react";

import { Page } from "@/components/blocks/page";
import { PageHeader } from "@/components/blocks/page-header";
import type { ApplySettings } from "@/features/apply/api/settings-api";
import type { Profile } from "@/features/profile/api/profile-api";
import { ConflictDialog } from "@/components/shared/profile/section-ui";
import { WORDING } from "@/lib/wording";

import type { OnboardingState } from "../../api/onboarding-api";
import { useWizard } from "@/features/onboarding/api/use-wizard";
import { WELCOME_LINE } from "@/features/onboarding/helpers/words";
import { WizardAside } from "./wizard-aside";
import { WizardNav } from "./wizard-nav";
import { WizardFrame } from "./wizard-frame";
import { WizardSteps } from "./wizard-progress";
import { WizardStep } from "./wizard-step";

/** The wizard once the profile and the steps passed are loaded, in its own frame: the steps in
 * the dark column, the header, the open step's card with its bar, the bar of buttons under it, what comes next
 * beside it on a wide screen,
 * and the profile's conflict dialog. Nothing puts the wizard off (owner, 2026-11-30). */
export function Wizard({
  profile,
  state,
  settings,
}: {
  profile: Profile;
  state: OnboardingState;
  settings: ApplySettings | undefined;
}) {
  const wizard = useWizard({ profile, state, settings });
  // Building your profile keeps Next waiting while it reads and writes.
  const [hold, setHold] = useState(false);
  return (
    <WizardFrame
      rail={
        <WizardSteps
          current={wizard.index}
          onOpen={(open) => {
            wizard.goTo(open);
          }}
          reachable={wizard.passed}
        />
      }
    >
      <div className="@container mx-auto w-full max-w-7xl">
        <Page>
          <PageHeader title={WORDING.welcome} description={WELCOME_LINE} />
          <div className="grid items-start gap-6 @5xl:grid-cols-[minmax(0,56rem)_minmax(16rem,1fr)]">
            <div className="flex w-full min-w-0 flex-col gap-4">
              <WizardStep
                wizard={wizard}
                settings={settings}
                onHold={setHold}
              />
              <WizardNav wizard={wizard} hold={hold} />
            </div>
            <WizardAside index={wizard.index} />
          </div>
        </Page>
      </div>

      <ConflictDialog
        open={wizard.conflict !== undefined}
        label={WORDING.yourProfile}
        onKeepEditing={wizard.keepEditing}
        onReload={wizard.reload}
      />
    </WizardFrame>
  );
}
