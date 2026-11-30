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
import { WizardNav } from "./wizard-nav";
import { WizardFrame } from "./wizard-frame";
import { WizardSteps } from "./wizard-progress";
import { WizardStep } from "./wizard-step";

/** The wizard once the profile and the steps passed are loaded, in its own frame: the steps in
 * the dark column, the header, the open step's card with its bar, the bar of buttons under it,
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
      <Page>
        <PageHeader title={WORDING.welcome} description={WELCOME_LINE} />
        <div className="flex w-full max-w-4xl flex-col gap-4">
          <WizardStep wizard={wizard} settings={settings} onHold={setHold} />
          <WizardNav wizard={wizard} hold={hold} />
        </div>
      </Page>

      <ConflictDialog
        open={wizard.conflict !== undefined}
        label={WORDING.yourProfile}
        onKeepEditing={wizard.keepEditing}
        onReload={wizard.reload}
      />
    </WizardFrame>
  );
}
