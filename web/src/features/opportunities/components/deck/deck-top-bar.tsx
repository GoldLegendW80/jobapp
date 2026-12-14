import { ShieldCheck, Zap } from "lucide-react";
import { Link } from "react-router";

import { PageHeader } from "@/components/blocks/page-header";
import { StatusPill } from "@/components/blocks/status-pill";
import { Badge } from "@/components/ui/badge";
import { WORDING } from "@/lib/wording";
import { cn } from "@/lib/utils";

import type { Mode } from "@/features/opportunities/api/opportunities-api";
import { MODE_WORDS } from "@/features/opportunities/helpers/deck/card-text";

/** What Discover is for, in one line under its title. */
export const DISCOVER_LINE = "Judge one posting at a time, best match first.";

/**
 * The page's header: its name, what it is for, the postings left (said politely when it changes),
 * and the mode a Like runs in, always in sight before a Like, linked to where it is changed. Full
 * auto stands out in the accent: there a Like is the approval to send.
 */
export function DeckTopBar({
  mode,
  left,
}: {
  mode: Mode;
  /** The postings left, while a card is shown. */
  left: number | undefined;
}) {
  const Icon = mode === "full_auto" ? Zap : ShieldCheck;
  return (
    <PageHeader
      title={WORDING.discover}
      description={DISCOVER_LINE}
      actions={
        <>
          <p aria-live="polite" className="tabular-nums">
            {left === undefined ? null : (
              <StatusPill className="px-3 py-1.5 text-sm">
                {left === 1 ? "1 posting left" : `${left} postings left`}
              </StatusPill>
            )}
          </p>
          <Badge
            variant={mode === "full_auto" ? "brand" : "outline"}
            asChild
            className={cn(
              "min-h-9 gap-1.5 rounded-full px-3 text-sm [&>svg]:size-4",
              mode === "full_auto"
                ? "hover:bg-brand/90"
                : "bg-card text-foreground hover:bg-accent",
            )}
          >
            <Link
              to="/settings/applications"
              aria-label={`A Like runs in ${MODE_WORDS[mode]}. Change it in the Applications settings`}
              data-testid="deck-mode"
            >
              <Icon aria-hidden="true" />
              {`${WORDING.like}: ${MODE_WORDS[mode]}`}
            </Link>
          </Badge>
        </>
      }
    />
  );
}
