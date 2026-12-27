import { Part, Parts } from "@/components/blocks/parts";
import { AdminFrame } from "@/components/shared/admin/admin-frame";
import { useTitle } from "@/hooks/use-title";

import { InviteDialog } from "../components/invite-dialog";
import { InvitesSection } from "../components/invites-section";
import { UsersSection } from "../components/users-section";
import { UsersSummary } from "../components/users-summary";

const PARTS = [
  {
    id: "accounts",
    label: "Accounts",
    description: "Who can sign in, their role and browsers.",
  },
  {
    id: "links",
    label: "Invitation links",
    description: "The links sent, used or revoked.",
  },
] as const;

/** Admin, Users: Invite someone first, the counts at a glance, then the accounts and the links,
 * one at a time beside their list. */
export function AdminUsersPage() {
  useTitle("Users");
  return (
    <AdminFrame actions={<InviteDialog />}>
      <UsersSummary />
      <Parts label="Users parts" parts={PARTS}>
        <Part id="accounts">
          <UsersSection />
        </Part>
        <Part id="links">
          <InvitesSection />
        </Part>
      </Parts>
    </AdminFrame>
  );
}
