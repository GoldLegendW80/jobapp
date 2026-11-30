import type { SavedSearch } from "@/features/jobs/api/searches-api";

/** A search that runs by its schedule, and when it runs next. */
export interface ScheduledRun {
  search: SavedSearch;
  at: string;
}

/** The searches that run by their schedule, the one that runs next first. */
export function scheduledRuns(
  searches: readonly SavedSearch[],
): ScheduledRun[] {
  const runs: (ScheduledRun & { time: number })[] = [];
  for (const search of searches) {
    const at = search.schedule.active ? search.schedule.next_run : null;
    const time = at ? Date.parse(at) : Number.NaN;
    if (!at || Number.isNaN(time)) continue;
    runs.push({ search, at, time });
  }
  return runs
    .sort((a, b) => a.time - b.time)
    .map(({ search, at }) => ({ search, at }));
}

/** The search that runs next by its schedule: the earliest `next_run` of the searches that run. */
export function nextSearch(
  searches: readonly SavedSearch[],
): { name: string; at: string; search: SavedSearch } | null {
  const next = scheduledRuns(searches)[0];
  return next
    ? { name: next.search.name, at: next.at, search: next.search }
    : null;
}
