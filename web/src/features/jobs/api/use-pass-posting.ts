import { useMutation, useQueryClient } from "@tanstack/react-query";

import {
  passPosting,
  undoPass,
} from "@/features/opportunities/api/opportunities-api";

import { jobsKey } from "./jobs-api";

type Handlers = {
  onSuccess?: () => void;
  onError?: (error: Error) => void;
};

/**
 * A Pass from the Jobs list or a posting's page, the same as a Pass on Discover (the posting is
 * Skipped, a swipe event), and its undo; the postings are read again after either.
 */
export function usePassPosting(handlers: Handlers = {}) {
  const client = useQueryClient();
  const refresh = () => {
    void client.invalidateQueries({ queryKey: jobsKey });
  };
  return useMutation({
    mutationFn: ({ id, undo }: { id: string; undo?: boolean }) =>
      undo ? undoPass(id) : passPosting(id),
    onSuccess: () => {
      refresh();
      handlers.onSuccess?.();
    },
    onError: (error) => {
      refresh();
      handlers.onError?.(error);
    },
  });
}
