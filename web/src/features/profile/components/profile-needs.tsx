import { CircleCheck, CircleDashed } from "lucide-react";
import { Link } from "react-router";

import { StatusPill } from "@/components/blocks/status-pill";
import { TitledCard } from "@/components/blocks/titled-card";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

import type { Profile } from "../api/profile-api";
import { readiness, type Readiness } from "../helpers/readiness";

/**
 * The top of the profile page, at every width: what each use of the profile (scoring postings,
 * writing CVs, filling forms) still lacks, in words, with the one button that fixes it. The fix of
 * the first use not ready is the page's primary action.
 */
export function ProfileNeeds({ profile }: { profile: Profile }) {
  const lines = readiness(profile);
  const first = lines.find((line) => !line.ready)?.name;
  return (
    <TitledCard
      title={first ? "What your profile still needs" : "Your profile is ready"}
      description={
        first
          ? "The search, your CVs and the forms read your profile. Each line says what is missing and opens the place that fixes it."
          : "Scoring postings, writing CVs and filling forms have what they need."
      }
      action={
        <p
          className="text-sm font-medium tabular-nums"
          data-testid="profile-completeness"
        >
          {profile.completeness.overall}% complete
        </p>
      }
      className="@container"
    >
      <ul aria-label="Ready for" className="grid gap-5 @2xl:grid-cols-3">
        {lines.map((line, index) => (
          <NeedLine
            key={line.name}
            line={line}
            primary={line.name === first}
            divided={index > 0}
          />
        ))}
      </ul>
    </TitledCard>
  );
}

function NeedLine({
  line,
  primary,
  divided,
}: {
  line: Readiness;
  primary: boolean;
  divided: boolean;
}) {
  return (
    <li
      className={cn(
        "flex min-w-0 flex-col items-start gap-2 text-sm",
        divided &&
          "border-t pt-5 @2xl:border-t-0 @2xl:border-l @2xl:pt-0 @2xl:pl-5",
      )}
    >
      <span className="flex w-full flex-wrap items-center justify-between gap-2">
        <span className="flex items-center gap-2 font-medium">
          {line.ready ? (
            <CircleCheck aria-hidden="true" className="size-4 text-success" />
          ) : (
            <CircleDashed
              aria-hidden="true"
              className="size-4 text-muted-foreground"
            />
          )}
          {line.name}
        </span>
        <StatusPill tone={line.ready ? "success" : "warning"}>
          {line.ready ? "Ready" : "Not ready yet"}
        </StatusPill>
      </span>
      {!line.ready && line.missing.length > 0 ? (
        <p className="text-muted-foreground">
          Missing: {line.missing.join(", ")}.
        </p>
      ) : null}
      {line.fix ? (
        <Button
          asChild
          variant={primary ? "default" : "outline"}
          size="sm"
          className="mt-auto"
        >
          <Link to={line.fix.href}>{line.fix.label}</Link>
        </Button>
      ) : null}
    </li>
  );
}
