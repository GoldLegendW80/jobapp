import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { describeError } from "@/lib/api";

import { applicationKey, getApplication, letAssistantApply } from "./apply-api";

/** Whether the api offers "Let the assistant apply" for this application (its detail, A37). */
export function useAssistantOffer(applicationId: string): boolean {
  const detail = useQuery({
    queryKey: applicationKey(applicationId),
    queryFn: ({ signal }) => getApplication(applicationId, signal),
  });
  return detail.data?.assistant_apply === true;
}

/**
 * "Let the assistant apply" (A37) for one application: on its answer the application, its posting
 * and the queue are read again; a refusal is shown in the api's own words.
 */
export function useLetAssistantApply(applicationId: string) {
  const queryClient = useQueryClient();
  const mutation = useMutation({
    mutationFn: () => letAssistantApply(applicationId),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ["apply"] });
    },
  });
  return {
    start: () => {
      mutation.mutate();
    },
    pending: mutation.isPending,
    error: mutation.isError ? describeError(mutation.error) : null,
  };
}
