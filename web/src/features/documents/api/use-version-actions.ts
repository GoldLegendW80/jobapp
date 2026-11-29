import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";

import {
  documentKey,
  failureSentence,
  restoreVersion,
  versionsKey,
  type DocumentOut,
  type VersionSummary,
} from "./documents-api";

/**
 * Restore of a version: it asks first (`restoring` is the version the dialog names), then puts
 * its text into the draft, whose drawn page becomes the latest version.
 */
export function useVersionActions(document: DocumentOut) {
  const queryClient = useQueryClient();
  const [restoring, setRestoring] = useState<VersionSummary>();
  const restore = useMutation({
    mutationFn: (number: number) => restoreVersion(document.id, number),
    onSuccess: (answer, number) => {
      queryClient.setQueryData(documentKey(document.id), answer);
      void queryClient.invalidateQueries({
        queryKey: versionsKey(document.id),
      });
      setRestoring(undefined);
      toast.success(
        `The draft has the text of version ${String(number)}. Its page is being drawn.`,
      );
    },
    onError: (error) => {
      toast.error(failureSentence(error));
    },
  });
  return {
    restoring,
    askRestore: setRestoring,
    restore,
    busy: restore.isPending,
  };
}
