import type { ReactNode } from "react";
import { Link } from "react-router";

import { PageBody } from "@/components/blocks/page";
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
import { GmailCard } from "@/features/account/components/gmail-card";
import { WELCOME } from "@/components/shared/onboarding/onboarding-gate";
import { useTitle } from "@/hooks/use-title";

import { NameCard } from "../components/name-card";
import { PasswordCard } from "../components/password-card";

/** /settings/account, Settings, Account (/account comes here, its query and hash kept): one
 * settings section per card, in three groups: your assistants (the model credential your agents
 * use, first), signing in (your name, your password), connected services (your Gmail where the
 * server offers it, GmailCard hides itself otherwise, the websites your browser is signed in to,
 * and your other keys). */
export function AccountPage() {
  useTitle("Account");
  const { data: user } = useMe();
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
      <PageBody>
        <AccountGroup label="Your assistants">
          <ModelAccessCard />
        </AccountGroup>
        <AccountGroup label="Signing in">
          <NameCard key={user.name} user={user} />
          <PasswordCard user={user} />
        </AccountGroup>
        <AccountGroup label="Connected services">
          <GmailCard />
          <BrowserCard />
          <Section
            className="break-inside-avoid"
            title="Other keys"
            description="Your own keys for the job feeds Find jobs reads."
          >
            <AdzunaKeyCard />
          </Section>
        </AccountGroup>
      </PageBody>
    </SettingsFrame>
  );
}

/** A group of the account's sections, under a small caps label like the sidebar's groups. */
function AccountGroup({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <div role="group" aria-label={label} className="flex flex-col gap-3">
      <p
        aria-hidden="true"
        className="border-b pb-2 text-xs font-medium tracking-[0.1em] text-muted-foreground uppercase"
      >
        {label}
      </p>
      <SettingsColumns>{children}</SettingsColumns>
    </div>
  );
}
