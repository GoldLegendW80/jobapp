import { CalendarClock } from "lucide-react";

import { LoadError } from "@/components/blocks/load-error";
import { TitledCard } from "@/components/blocks/titled-card";
import { ScheduleSearch } from "@/components/shared/jobs/schedule-search";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useSavedSearches } from "@/features/jobs/api/use-saved-searches";
import { scheduleWords } from "@/features/jobs/helpers/saved-searches";
import { formatDateTime } from "@/lib/format";

import { scheduledRuns } from "../helpers/next-search";

/** How many of the other scheduled searches the card names. */
const LATER = 3;

/**
 * The search that runs next by its schedule, when, and how it is scheduled, then the next runs of
 * the other scheduled searches; its action opens that search's schedule in place. With none
 * scheduled, it opens the main search's.
 */
export function NextSearchCard() {
  const searches = useSavedSearches();
  const runs = scheduledRuns(searches.data?.items ?? []);
  const [next, ...later] = runs;
  const scheduled =
    next?.search ?? searches.data?.items.find((one) => one.main);
  return (
    <TitledCard title="Scheduled searches">
      {searches.isError ? (
        <LoadError query={searches}>Your searches could not be read.</LoadError>
      ) : null}
      {searches.isPending ? (
        <div role="status">
          <span className="sr-only">Loading your searches</span>
          <Skeleton aria-hidden="true" className="h-16 w-full" />
        </div>
      ) : null}
      {searches.isSuccess ? (
        <div className="flex flex-col gap-4">
          <div className="flex items-start gap-3">
            <span
              aria-hidden="true"
              className="flex size-11 shrink-0 items-center justify-center rounded-full bg-brand text-brand-foreground"
            >
              <CalendarClock className="size-5" />
            </span>
            <div className="flex min-w-0 flex-col">
              <span className="truncate text-base font-semibold">
                {next ? next.search.name : "None scheduled"}
              </span>
              <span className="text-[13px] text-muted-foreground">
                {next
                  ? `${formatDateTime(next.at)}. ${scheduleWords(next.search.schedule)}.`
                  : "Searches run only when you start them. A schedule runs one by itself."}
              </span>
            </div>
          </div>
          {later.length ? (
            <ul aria-label="Then" className="flex flex-col gap-1.5 text-sm">
              {later.slice(0, LATER).map((run) => (
                <li key={run.search.id} className="flex justify-between gap-3">
                  <span className="truncate">{run.search.name}</span>
                  <span className="shrink-0 text-muted-foreground">
                    {formatDateTime(run.at)}
                  </span>
                </li>
              ))}
            </ul>
          ) : null}
          {scheduled ? (
            <ScheduleSearch search={scheduled}>
              {(open) => (
                <Button
                  type="button"
                  variant={next ? "outline" : "default"}
                  className="h-11 self-start"
                  aria-haspopup="dialog"
                  onClick={open}
                >
                  {next ? (
                    <>
                      Change the schedule{" "}
                      <span className="sr-only">of {next.search.name}</span>
                    </>
                  ) : (
                    "Schedule a search"
                  )}
                </Button>
              )}
            </ScheduleSearch>
          ) : null}
        </div>
      ) : null}
    </TitledCard>
  );
}
