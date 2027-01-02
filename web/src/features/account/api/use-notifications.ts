import {
  useMutation,
  useQuery,
  useQueryClient,
  type QueryClient,
} from "@tanstack/react-query";
import { useEffect } from "react";

import { useKnownMe, useMe } from "@/features/auth/api/use-me";
import {
  currentEndpoint,
  keepTurnedOn,
  pushPermission,
  pushSupported,
  subscribe,
  turnedOn,
  unsubscribe,
} from "@/lib/push";

import {
  deleteDevice,
  getNotifications,
  notificationsKey,
  putDevice,
  putKind,
  testDevice,
  type Notifications,
} from "./notifications-api";

export function useNotifications() {
  return useQuery({
    queryKey: notificationsKey,
    queryFn: ({ signal }) => getNotifications(signal),
  });
}

/** The person said no to the browser's question, or closed it. */
export class NotAllowed extends Error {}

async function turnOn(user: string, serverKey: string): Promise<void> {
  const address = await subscribe(serverKey);
  const { id } = await putDevice(address);
  keepTurnedOn({ user, device: id, endpoint: address.endpoint, serverKey });
}

async function forgetHere(): Promise<void> {
  await unsubscribe();
  keepTurnedOn(null);
}

function useSaved<T>(mutationFn: (value: T) => Promise<void>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn,
    onSettled: () => client.invalidateQueries({ queryKey: notificationsKey }),
  });
}

/** Asks the browser, then has this server notify it. Called from a click: browsers want one. */
export function useTurnOnHere() {
  const { data: user } = useMe();
  return useSaved(async (serverKey: string) => {
    if ((await Notification.requestPermission()) !== "granted")
      throw new NotAllowed();
    if (user) await turnOn(user.id, serverKey);
  });
}

/** Turns this browser's notifications off: the server forgets it first, so none is on its way. */
export function useTurnOffHere() {
  return useSaved(async (device: string) => {
    await deleteDevice(device);
    // The server sends nothing any more, whatever the browser answers.
    await forgetHere().catch(() => undefined);
  });
}

export function useRemoveDevice() {
  return useSaved(deleteDevice);
}

/** After a failure the devices are read again: the server may have forgotten this one. */
export function useTestNotification() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: testDevice,
    onError: () => client.invalidateQueries({ queryKey: notificationsKey }),
  });
}

export function useSetKind() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ key, on }: { key: string; on: boolean }) => putKind(key, on),
    onSuccess: (_, { key, on }) => {
      client.setQueryData<Notifications>(
        notificationsKey,
        (old) =>
          old && {
            ...old,
            kinds: old.kinds.map((kind) =>
              kind.key === key ? { ...kind, on } : kind,
            ),
          },
      );
    },
  });
}

/**
 * Keeps the notifications of a browser where they are on: a new session, a new address given by
 * the browser or a new key of the server each need the server told again. Off when somebody
 * else signs in here, and when the person removed this browser from another one: but if the session
 * ends here before the next visit, the next sign in turns it on again.
 */
async function keepOn(client: QueryClient, user: string): Promise<void> {
  const on = turnedOn();
  if (!on) return;
  if (on.user !== user) {
    await forgetHere();
    return;
  }
  if (pushPermission() !== "granted") return;
  const now = await client.query({
    queryKey: notificationsKey,
    queryFn: ({ signal }) => getNotifications(signal),
  });
  if (!now.public_key) return;
  const listed = now.devices.find((device) => device.id === on.device);
  const same =
    now.public_key === on.serverKey &&
    (await currentEndpoint()) === on.endpoint;
  if (same && listed?.current) return;
  if (same && !listed && !on.ended) {
    await forgetHere();
    return;
  }
  await turnOn(user, now.public_key);
  await client.invalidateQueries({ queryKey: notificationsKey });
}

/** For the app's frame: once per page load and per person signed in. */
export function useKeepNotificationsOn(): void {
  const client = useQueryClient();
  const { data: user } = useKnownMe();
  const id = user === undefined ? undefined : (user?.id ?? null);
  useEffect(() => {
    if (id === undefined || !pushSupported()) return;
    if (id === null) {
      const on = turnedOn();
      if (on) keepTurnedOn({ ...on, ended: true });
      return;
    }
    // Offline, or a browser that refuses: the next page load tries again.
    keepOn(client, id).catch(() => undefined);
  }, [client, id]);
}
