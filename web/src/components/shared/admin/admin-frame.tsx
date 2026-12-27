import type { ReactNode } from "react";

import { PageBody } from "@/components/blocks/page";
import { PageTabs } from "@/components/blocks/page-tabs";
import { SettingsFrame } from "@/components/shared/profile/settings-frame";

const VIEWS = [
  { to: "/admin/users", label: "Users" },
  { to: "/admin/agents", label: "Agents" },
] as const;

/**
 * Settings, Admin: the Settings header and its tabs, then Admin's two views, Users and Agents, as
 * tabs of their own, each at its own address. `actions` are the open view's own (Invite someone
 * on Users).
 */
export function AdminFrame({
  actions,
  children,
}: {
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <SettingsFrame actions={actions}>
      <PageTabs label="Admin views" tabs={VIEWS} fill>
        <PageBody fill>{children}</PageBody>
      </PageTabs>
    </SettingsFrame>
  );
}
