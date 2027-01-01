import { Download, IdCard, LogOut, Settings } from "lucide-react";
import { Link } from "react-router";

import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import type { User } from "@/features/auth/api/auth-api";
import { useAuth } from "@/features/auth/helpers/auth-context";
import { useInstallWay } from "@/hooks/use-pwa";

import { initials } from "./initials";

/**
 * The account menu at the right of the header: who is signed in, and Sign out. On a phone, Profile
 * and Settings too (Settings' tabs hold the account and, for an admin, Admin): a wide screen has
 * them in its sidebar, and one destination has one link on screen. Where the browser can install
 * the app and has not, the way to its card in Settings, Account.
 */
export function UserMenu({
  user,
  navigation = false,
}: {
  user: User;
  /** Show Profile and Settings here: the phone has no sidebar, and its tab bar no room for them. */
  navigation?: boolean;
}) {
  const { signOut, signingOut } = useAuth();
  const install = useInstallWay();
  const label = user.name || user.email;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          className="h-11 max-w-60 gap-2.5 pr-1.5 pl-1 sm:pr-4"
          aria-label={`Account menu, ${label}`}
        >
          <Avatar aria-hidden="true" className="size-9">
            <AvatarFallback className="bg-frame text-xs font-semibold text-brand">
              {initials(user)}
            </AvatarFallback>
          </Avatar>
          <span className="hidden truncate text-[15px] font-semibold sm:inline">
            {label}
          </span>
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        align="end"
        className="w-64 max-w-[calc(100vw-2rem)]"
      >
        <DropdownMenuLabel className="flex flex-col gap-0.5 font-normal">
          <span className="truncate font-medium">{user.name}</span>
          <span className="truncate text-xs text-muted-foreground">
            {user.email}
          </span>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        {navigation ? (
          <>
            <DropdownMenuItem asChild>
              <Link to="/profile">
                <IdCard aria-hidden="true" />
                Profile
              </Link>
            </DropdownMenuItem>
            <DropdownMenuItem asChild>
              <Link to="/settings">
                <Settings aria-hidden="true" />
                Settings
              </Link>
            </DropdownMenuItem>
            <DropdownMenuSeparator />
          </>
        ) : null}
        {install === "prompt" || install === "ios" ? (
          <DropdownMenuItem asChild>
            <Link to="/settings/account#install">
              <Download aria-hidden="true" />
              Install jobapp
            </Link>
          </DropdownMenuItem>
        ) : null}
        <DropdownMenuItem
          disabled={signingOut}
          onSelect={() => {
            signOut();
          }}
        >
          <LogOut aria-hidden="true" />
          {signingOut ? "Signing out" : "Sign out"}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
