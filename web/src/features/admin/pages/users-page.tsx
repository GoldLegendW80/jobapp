import { AdminFrame } from "@/components/shared/admin/admin-frame";
import { useTitle } from "@/hooks/use-title";

import { InviteDialog } from "../components/invite-dialog";
import { InvitesSection } from "../components/invites-section";
import { UsersSection } from "../components/users-section";
import { UsersSummary } from "../components/users-summary";

/** Admin, Users: Invite someone first, the counts at a glance, the accounts, then the links. */
export function AdminUsersPage() {
  useTitle("Users");
  return (
    <AdminFrame actions={<InviteDialog />}>
      <UsersSummary />
      <UsersSection />
      <InvitesSection />
    </AdminFrame>
  );
}
