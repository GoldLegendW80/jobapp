import { Link2, ShieldCheck, Users } from "lucide-react";

import { KeyFigure } from "@/components/blocks/key-figure";

import { INVITES_PAGE_SIZE } from "../api/admin-api";
import { useInvites } from "../api/use-invites";
import { useUsers } from "../api/use-users";

/**
 * The top of Admin, Users: how many accounts, how many active admins, how many links still work.
 * It reads the first page of each list, the one its section opens on; a count it cannot make from
 * that page alone says what it counted.
 */
export function UsersSummary() {
  const users = useUsers(0).data;
  const invites = useInvites(0).data;
  if (!users && !invites) return null;

  const everyAccount = users ? users.items.length >= users.total : false;
  const disabled = users?.items.filter((user) => !user.is_active).length ?? 0;
  const everyLink = invites ? invites.items.length >= invites.total : false;
  const open =
    invites?.items.filter((invite) => invite.status === "active").length ?? 0;

  return (
    <section
      aria-label="Accounts and links at a glance"
      className="grid grid-cols-2 gap-2 sm:gap-4 lg:grid-cols-3 [&>:last-child:nth-child(odd)]:col-span-2 lg:[&>:last-child:nth-child(odd)]:col-span-1"
    >
      {users ? (
        <>
          <KeyFigure
            label="Accounts"
            value={users.total}
            icon={Users}
            note={
              everyAccount
                ? disabled
                  ? `${String(disabled)} disabled`
                  : "All can sign in"
                : undefined
            }
          />
          <KeyFigure
            label="Admins"
            value={users.active_admins}
            icon={ShieldCheck}
            note="Active"
          />
        </>
      ) : null}
      {invites ? (
        <KeyFigure
          label="Open links"
          value={open}
          icon={Link2}
          note={
            everyLink
              ? "Not used, revoked or expired yet"
              : `Among the newest ${String(INVITES_PAGE_SIZE)} links`
          }
        />
      ) : null}
    </section>
  );
}
