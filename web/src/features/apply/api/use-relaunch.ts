import {
  useMutation,
  useQueryClient,
  type UseMutationOptions,
} from "@tanstack/react-query";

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
export function useRelaunch(
  postingsOf: (ids: readonly string[]) => readonly string[],
  handlers: Pick<
    UseMutationOptions<Relaunched, Error, RelaunchRequest>,
    "onSuccess" | "onError"
  >,
) {
  const queryClient = useQueryClient();
  return useMutation({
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
