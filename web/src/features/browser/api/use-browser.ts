import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationOptions,
  type UseQueryOptions,
} from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";

import {
  browserQueryKey,
  forgetLogins,
  getBrowser,
  giveBack,
  liveTicket,
  takeOver,
  type Browser,
} from "./browser-api";

/**
 * The person's browser (GET /api/browser). Each place reads it as often as what it shows needs:
 * `options` holds when it reads and how often.
 */
export function useBrowser(
  options: Pick<
    UseQueryOptions<Browser, Error, Browser, typeof browserQueryKey>,
    "enabled" | "refetchInterval" | "refetchOnMount"
  > = {},
) {
  return useQuery({
    queryKey: browserQueryKey,
    queryFn: ({ signal }) => getBrowser(signal),
    ...options,
  });
}

/**
 * The browser as read since the calling component mounted, or since `enabled` last turned true,
 * every `refetchInterval` while `enabled`: undefined until such a read succeeds, since the cache
 * may hold a lease that has ended.
 */
export function useFreshBrowser(
  refetchInterval: number,
  enabled = true,
): Browser | undefined {
  const client = useQueryClient();
  const reads = () =>
    client.getQueryState(browserQueryKey)?.dataUpdateCount ?? 0;
  // The successful reads of the browser before that moment: a failed read keeps the cache.
  const [since, setSince] = useState(() => ({ enabled, before: reads() }));
  if (since.enabled !== enabled) setSince({ enabled, before: reads() });
  const query = useBrowser({
    refetchInterval,
    refetchOnMount: "always",
    enabled,
  });
  const { refetch } = query;
  const wasEnabled = useRef(enabled);
  useEffect(() => {
    // Turned on after the mount: a cache within its stale time is not read again by itself.
    if (enabled && !wasEnabled.current) void refetch({ cancelRefetch: false });
    wasEnabled.current = enabled;
  }, [enabled, refetch]);
  // `dataUpdatedAt` is read so that every successful read renders again.
  const fresh = query.dataUpdatedAt > 0 && reads() > since.before;
  return fresh ? query.data : undefined;
}

/** "Forget all logins": the browser is read again however it ends. */
export function useForgetLogins(
  handlers: Pick<UseMutationOptions<void>, "onSuccess">,
) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: forgetLogins,
    ...handlers,
    onSettled: () => {
      void client.invalidateQueries({ queryKey: browserQueryKey });
    },
  });
}

/**
 * The calls of one live view, `viewer`, of the browser's window `slot`: the one use ticket of its
 * screen, and taking the keyboard and the mouse from the assistant or giving them back, each
 * answered with who holds them now.
 */
export function useLiveView(viewer: string, slot = 0) {
  return useMemo(
    () => ({
      ticket: () => liveTicket(viewer, slot),
      takeOver: () => takeOver(viewer, slot),
      giveBack: () => giveBack(viewer, slot),
    }),
    [viewer, slot],
  );
}
