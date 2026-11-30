/**
 * The Overview's own reads: how many postings a list query holds. Everything else it shows comes
 * from the hooks of the features that own the data (jobs, apply, agents).
 */
import { useQuery } from "@tanstack/react-query";

import {
  jobListPageSchema,
  jobsKey,
  listQuery,
} from "@/features/jobs/api/jobs-api";
import type { JobFilters } from "@/features/jobs/helpers/filters";
import { request } from "@/lib/api";

/** Under the jobs' prefix: whatever reads the postings again reads these counts again. */
export const postingCountKey = (query: string) =>
  [...jobsKey, "count", query] as const;

/** GET /api/jobs with one row asked for: only the total of the query is read. */
export async function countPostings(
  query: string,
  signal?: AbortSignal,
): Promise<number> {
  const params = new URLSearchParams(query);
  params.set("limit", "1");
  const page = await request(`/jobs?${params.toString()}`, {
    signal,
    timeoutMs: 15_000,
    validate: (data) => jobListPageSchema.parse(data),
  });
  return page.total;
}

/** How many postings `filters` hold. */
export function usePostingCount(filters: JobFilters) {
  const query = listQuery(filters);
  return useQuery({
    queryKey: postingCountKey(query),
    queryFn: ({ signal }) => countPostings(query, signal),
  });
}
