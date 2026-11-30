import { Link } from "react-router";

import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { Card, CardContent } from "@/components/ui/card";

import { photoUrl } from "../api/photo-api";
import type { Profile } from "../api/profile-api";

/**
 * The side rail of the profile page, kept in view on a wide screen: the person at a glance
 * (photo, name and headline), and where the search is set. What the profile still lacks opens
 * the page (profile-needs.tsx).
 */
export function ProfileRail({ profile }: { profile: Profile }) {
  const identity = profile.sections.identity;
  const name = identity.full_name ?? "Your name";
  const initials =
    (identity.full_name ?? "")
      .split(/\s+/)
      .map((word) => word[0] ?? "")
      .join("")
      .slice(0, 2)
      .toUpperCase() || "?";
  return (
    <div className="flex flex-col gap-4 @4xl:sticky @4xl:top-24">
      <Card role="region" aria-label="You">
        <CardContent>
          <div className="flex items-center gap-4">
            <Avatar className="size-14">
              {profile.has_photo && profile.photo_etag ? (
                <AvatarImage src={photoUrl(profile.photo_etag)} alt="" />
              ) : null}
              <AvatarFallback>{initials}</AvatarFallback>
            </Avatar>
            <div className="min-w-0">
              <p className="font-medium break-words">{name}</p>
              {identity.headline ? (
                <p className="text-sm text-muted-foreground">
                  {identity.headline}
                </p>
              ) : (
                <Link
                  to="/profile/contact"
                  className="text-sm text-muted-foreground underline underline-offset-4"
                >
                  Add a headline
                </Link>
              )}
            </div>
          </div>
        </CardContent>
      </Card>
      <p className="px-3 text-sm text-muted-foreground">
        What the search looks for is in{" "}
        <Link
          to="/settings/search"
          className="font-medium text-foreground underline underline-offset-4"
        >
          Settings, Search
        </Link>
        .
      </p>
    </div>
  );
}
