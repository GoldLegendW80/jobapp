import {
  useMutation,
  useQueries,
  useQueryClient,
  type UseMutationOptions,
} from "@tanstack/react-query";

import { getJob, jobKey } from "@/features/jobs/api/jobs-api";

import { applicationsKey, recentApplicationsKey } from "./apply-api";
import { queueKey } from "./queue-api";
import {
  relaunchApplications,
  type Relaunched,
  type RelaunchRequest,
} from "./relaunch-api";

/**
 * "Relaunch N" for exactly the applications listed; whatever the answer, the recent
 * applications, the queue and the postings of those listed are read again.
 */
/** The relaunch underway, so the dialog holds while it is answered. */
export const relaunchMutationKey = ["applications", "relaunch"] as const;

export function useRelaunch(
  postingsOf: (ids: readonly string[]) => readonly string[],
  handlers: Pick<
    UseMutationOptions<Relaunched, Error, RelaunchRequest>,
    "onSuccess" | "onError"
  >,
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: relaunchMutationKey,
    mutationFn: relaunchApplications,
    ...handlers,
    onSettled: (_answer, _error, asked) => {
      void queryClient.invalidateQueries({ queryKey: recentApplicationsKey });
      void queryClient.invalidateQueries({ queryKey: queueKey });
      for (const postingId of new Set(postingsOf(asked.ids)))
        void queryClient.invalidateQueries({
          queryKey: applicationsKey(postingId),
        });
    },
  });
}

/** The postings of a confirmation, each read only when its names are not known yet. */
export function useListedPostings(
  listed: readonly { postingId: string; read: boolean }[],
) {
  return useQueries({
    queries: listed.map(({ postingId, read }) => ({
      queryKey: jobKey(postingId),
      queryFn: ({ signal }: { signal: AbortSignal }) =>
        getJob(postingId, signal),
      enabled: read,
    })),
  });
}
