import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { describeError } from "@/lib/api";

import {
  passPosting,
  refusedOf,
  undoPass,
} from "@/features/opportunities/api/opportunities-api";

import { jobsKey } from "./jobs-api";

type Pass = { id: string; named: string; undo?: boolean };

/**
 * A Pass from the Jobs list or a posting's page, the same as a Pass on Discover (the posting is
 * Skipped, a swipe event), and its undo; the postings are read again after either. The toasts are
 * raised here, not per call: the Pass moves the row out of the list, and a call's own callbacks
 * do not run once the row is gone.
 */
export function usePassPosting() {
  const client = useQueryClient();
  const refresh = () => {
    void client.invalidateQueries({ queryKey: jobsKey });
  };
  const mutation = useMutation({
    mutationFn: ({ id, undo }: Pass) => (undo ? undoPass(id) : passPosting(id)),
    onSuccess: (_done, { id, named, undo }) => {
      refresh();
      if (undo) return;
      toast.success(`Passed ${named}. It is now Skipped.`, {
        duration: 10_000,
        action: {
          label: "Undo",
          onClick: () => {
            mutation.mutate({ id, named, undo: true });
          },
        },
      });
    },
    onError: (error, { undo }) => {
      refresh();
      toast.error(
        `${undo ? "The Pass could not be undone" : "Not passed"}: ${refusedOf(error)?.detail ?? describeError(error)}`,
      );
    },
  });
  return mutation;
}
