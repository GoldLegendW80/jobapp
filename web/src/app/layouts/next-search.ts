import type { SavedSearch } from "@/features/jobs/api/searches-api";

/** The search that runs next by its schedule: the earliest `next_run` of the searches that run. */
export function nextSearch(
  searches: readonly SavedSearch[],
): { name: string; at: string } | null {
  let next: { name: string; at: string; time: number } | null = null;
  for (const search of searches) {
    const at = search.schedule.active ? search.schedule.next_run : null;
    const time = at ? Date.parse(at) : Number.NaN;
    if (!at || Number.isNaN(time)) continue;
    if (!next || time < next.time) next = { name: search.name, at, time };
  }
  return next ? { name: next.name, at: next.at } : null;
}
