import { Send } from "lucide-react";
import { Link } from "react-router";

import { EmptyState } from "@/components/blocks/empty-state";
import { LoadError } from "@/components/blocks/load-error";
import { StatusPill } from "@/components/blocks/status-pill";
import { TitledCard } from "@/components/blocks/titled-card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useQueue } from "@/features/apply/api/use-queue";

import { stateWords, underWay } from "../helpers/overview";

/** How many applications the card lists; Applications holds them all. */
const ROWS = 6;

/** The applications the app works on now, each with where it stands; each opens its posting. */
export function UnderWayCard() {
  const queue = useQueue();
  const items = underWay(queue.data?.items ?? []);
  return (
    <TitledCard
      title="Applications under way"
      action={
        <Button asChild variant="outline" className="h-11">
          <Link to="/applications">Applications</Link>
        </Button>
      }
    >
      {queue.isError ? (
        <LoadError query={queue}>
          Your applications could not be read.
        </LoadError>
      ) : null}
      {queue.isPending ? (
        <div role="status" className="flex flex-col gap-3">
          <span className="sr-only">Loading your applications</span>
          {[0, 1].map((row) => (
            <Skeleton key={row} aria-hidden="true" className="h-11 w-full" />
          ))}
        </div>
      ) : null}
      {queue.isSuccess && !items.length ? (
        <EmptyState
          flat
          icon={Send}
          title="Nothing under way"
          description="Apply to a match, or Like postings in Discover: their applications show here while the app works on them."
          actions={
            <Button asChild variant="outline" className="h-11">
              <Link to="/discover">Open Discover</Link>
            </Button>
          }
        />
      ) : null}
      {items.length ? (
        <ul aria-label="Applications under way" className="-mx-2 flex flex-col">
          {items.slice(0, ROWS).map((item) => {
            const state = stateWords(item);
            return (
              <li key={item.id}>
                <Link
                  to={`/jobs/${item.posting_id}`}
                  className="flex min-h-11 items-center gap-3 rounded-lg px-2 py-2.5 outline-none hover:bg-muted focus-visible:ring-[3px] focus-visible:ring-ring/50"
                >
                  <span className="flex min-w-0 flex-1 flex-col">
                    <span className="truncate text-[15px] font-semibold">
                      {item.title}
                    </span>
                    <span className="truncate text-[13px] text-muted-foreground">
                      {item.company}
                    </span>
                  </span>
                  <StatusPill tone={state.tone}>{state.label}</StatusPill>
                </Link>
              </li>
            );
          })}
          {items.length > ROWS ? (
            <li className="px-2 pt-2 text-sm text-muted-foreground">
              And {items.length - ROWS} more in Applications.
            </li>
          ) : null}
        </ul>
      ) : null}
    </TitledCard>
  );
}
