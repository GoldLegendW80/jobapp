import { Link, useSearchParams } from "react-router";

import { Part, Parts } from "@/components/blocks/parts";
import { Section } from "@/components/blocks/section";
import {
  SettingsColumns,
  SettingsFrame,
} from "@/components/shared/profile/settings-frame";
import { Button } from "@/components/ui/button";
import { ModelAccessCard } from "@/features/account/components/model-access-card";
import { useMe } from "@/features/auth/api/use-me";
import { BrowserCard } from "@/features/account/components/browser-card";
import { AdzunaKeyCard } from "@/components/shared/jobs/job-feeds-ui";
import { InstallCard } from "@/features/account/components/install-card";
import { NotificationsCard } from "@/features/account/components/notifications-card";
import { GmailCard } from "@/features/account/components/gmail-card";
import { WELCOME } from "@/components/shared/onboarding/onboarding-gate";
import { useTitle } from "@/hooks/use-title";

import { NameCard } from "../components/name-card";
import { PasswordCard } from "../components/password-card";

const PARTS = [
  {
    id: "assistants",
    label: "Your assistants",
    description: "The key your assistants run on.",
  },
  {
    id: "signing-in",
    label: "Signing in",
    description: "Your name and your password.",
  },
  {
    id: "services",
    label: "Connected services",
    description: "Gmail and the websites your browser is signed in to.",
  },
  {
    id: "keys",
    label: "Other keys",
    description: "Your keys for the job feeds.",
  },
  {
    id: "app",
    label: "On this device",
    description: "Install jobapp, and its notifications.",
  },
] as const;

/** /settings/account, Settings, Account (/account comes here, its query and hash kept): one
 * settings section per card, in five parts shown one at a time beside their list: your
 * assistants (the model credential your agents use, first), signing in (your name, your
 * password), connected services (your Gmail where the server offers it, GmailCard hides itself
 * otherwise, the websites your browser is signed in to), your other keys and the app on this
 * device (install it, its notifications); a hash such as
 * `#adzuna-key` opens the part that holds it, and the return from Google (`?gmail=`) opens
 * Connected services, where GmailCard tells how it went. */
export function AccountPage() {
  useTitle("Account");
  const { data: user } = useMe();
  const [params] = useSearchParams();
  // Inside RequireAuth there is always a user; the check keeps the types honest.
  if (!user) return null;
  return (
    <SettingsFrame
      actions={
        <Button asChild variant="outline">
          <Link to={WELCOME}>Open the setup wizard</Link>
        </Button>
      }
    >
      <Parts
        label="Account parts"
        parts={PARTS}
        opens={params.has("gmail") ? "services" : undefined}
      >
        <Part id="assistants">
          <ModelAccessCard />
        </Part>
        <Part id="signing-in">
          <SettingsColumns>
            <NameCard key={user.name} user={user} />
            <PasswordCard user={user} />
          </SettingsColumns>
        </Part>
        <Part id="services">
          <SettingsColumns>
            <GmailCard />
            <BrowserCard />
          </SettingsColumns>
        </Part>
        <Part id="keys">
          <Section
            title="Other keys"
            description="Your own keys for the job feeds Find jobs reads."
          >
            <AdzunaKeyCard />
          </Section>
        </Part>
        <Part id="app">
          <SettingsColumns>
            <InstallCard />
            <NotificationsCard />
          </SettingsColumns>
        </Part>
      </Parts>
    </SettingsFrame>
  );
}
