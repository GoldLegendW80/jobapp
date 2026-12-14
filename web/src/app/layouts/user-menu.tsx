import { IdCard, LogOut, Settings } from "lucide-react";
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

import { initials } from "./initials";

/**
 * The account menu at the right of the header: Profile on a phone (a wide screen has it in the
 * sidebar), Settings (its tabs hold the account and, for an admin, Admin), and Sign out. Activity
 * is in the main navigation.
 */
export function UserMenu({
  user,
  profileLink = false,
}: {
  user: User;
  /** Show Profile here: the phone's tab bar has no room for it. */
  profileLink?: boolean;
}) {
  const { signOut, signingOut } = useAuth();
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
        {profileLink ? (
          <DropdownMenuItem asChild>
            <Link to="/profile">
              <IdCard aria-hidden="true" />
              Profile
            </Link>
          </DropdownMenuItem>
        ) : null}
        <DropdownMenuItem asChild>
          <Link to="/settings">
            <Settings aria-hidden="true" />
            Settings
          </Link>
        </DropdownMenuItem>
        <DropdownMenuSeparator />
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
