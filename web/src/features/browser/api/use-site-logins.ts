import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationOptions,
} from "@tanstack/react-query";
import { useCallback } from "react";
import { browserQueryKey, startSession, type Session } from "./browser-api";
import {
  getSiteLogins,
  siteDone,
  siteLoginsQueryKey,
  type SiteDone,
} from "./site-logins-api";

/** The job websites the person's browser keeps a login of (GET /api/browser/sites). */
export function useSiteLogins() {
  return useQuery({
    queryKey: siteLoginsQueryKey,
    queryFn: ({ signal }) => getSiteLogins(signal),
  });
}

/** A website's Sign in: the person's own session at `url`, or a place in the queue. */
export function useStartSignIn(
  url: string,
  handlers: Pick<UseMutationOptions<Session>, "onSuccess">,
) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => startSession("signin", url),
    ...handlers,
    onSuccess: (...args) => {
      void client.invalidateQueries({ queryKey: browserQueryKey });
      return handlers.onSuccess?.(...args);
    },
  });
}

/** Done of a website's Sign in: ends the session and says whether the login was kept. */
export function useSiteDone(
  url: string,
  handlers: Pick<UseMutationOptions<SiteDone>, "onSuccess">,
) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => siteDone(url),
    ...handlers,
    onSuccess: (...args) => {
      void client.invalidateQueries({ queryKey: browserQueryKey });
      return handlers.onSuccess?.(...args);
    },
  });
}

const openedKey = ["site-signin", "opened"] as const;

/**
 * Whether the person opened this website's Sign in and has not clicked Done yet. The tab keeps
 * one such website, in the query client rather than the row: Find jobs is a drawer on a phone and
 * a dialog above, so crossing that width mounts the row again mid session (b7). Opening another
 * website's Sign in closes this one's, as the person has one sign in session.
 */
export function useSignInOpened(host: string | null) {
  const client = useQueryClient();
  const { data } = useQuery({
    queryKey: openedKey,
    queryFn: () => client.getQueryData<string | null>(openedKey) ?? null,
    enabled: false,
    staleTime: Infinity,
    gcTime: Infinity,
  });
  const opened = host !== null && data === host;
  const setOpened = useCallback(
    (value: boolean) => {
      if (value) client.setQueryData(openedKey, host);
      else if (client.getQueryData(openedKey) === host)
        client.setQueryData(openedKey, null);
    },
    [client, host],
  );
  return [opened, setOpened] as const;
}
