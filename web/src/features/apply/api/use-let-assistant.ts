import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { jobsKey } from "@/features/jobs/api/jobs-api";
import { describeError, errorDetail } from "@/lib/api";

import {
  applicationKey,
  applicationsKey,
  letAssistantApply,
  refusalOf,
} from "./apply-api";
import { queueKey, type QueueItem } from "./queue-api";

/**
 * "Let the assistant apply" (A37) from a place with no card of its own, the Overview's row: the
 * click, a toast with the answer, and the queue, the posting's application and its detail read
 * again, so the row shows the assistant's run as for any other run.
 */
export function useLetAssistant() {
  const queryClient = useQueryClient();
  const refresh = (item: QueueItem) => {
    void queryClient.invalidateQueries({ queryKey: queueKey });
    void queryClient.invalidateQueries({ queryKey: jobsKey });
    void queryClient.invalidateQueries({
      queryKey: applicationsKey(item.posting_id),
    });
    void queryClient.invalidateQueries({ queryKey: applicationKey(item.id) });
  };
  return useMutation({
    mutationFn: (item: QueueItem) => letAssistantApply(item.id),
    onSuccess: (_started, item) => {
      toast.success(
        `The assistant is applying to ${item.title} at ${item.company}. You confirm before anything is sent.`,
      );
      refresh(item);
    },
    onError: (error, item) => {
      toast.error(
        refusalOf(error)?.detail ?? errorDetail(error) ?? describeError(error),
      );
      refresh(item);
    },
  });
}
