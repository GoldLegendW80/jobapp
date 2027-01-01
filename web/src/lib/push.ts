/**
 * This browser's side of notifications: its permission, its subscription at its own push service,
 * and for whom they are on here. No request to the api: src/features/account/api/ has them.
 */

/** What a browser gives the server so that it can be reached. */
export interface PushAddress {
  endpoint: string;
  p256dh: string;
  auth: string;
}

/** Notifications exist here: a secure page, with a service worker. An iPhone has them in the
 * installed app only. */
export function pushSupported(): boolean {
  return (
    "serviceWorker" in navigator &&
    "PushManager" in window &&
    "Notification" in window
  );
}

export function pushPermission(): NotificationPermission {
  return pushSupported() ? Notification.permission : "default";
}

async function manager(): Promise<PushManager> {
  // `ready` waits for ever where no worker is registered (development).
  if (!(await navigator.serviceWorker.getRegistration()))
    throw new Error("no service worker");
  return (await navigator.serviceWorker.ready).pushManager;
}

function toBytes(text: string): Uint8Array<ArrayBuffer> {
  const plain = atob(text.replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(plain, (char) => char.charCodeAt(0));
}

function toText(bytes: ArrayBuffer | null): string {
  return btoa(String.fromCharCode(...new Uint8Array(bytes ?? [])))
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
}

/** The address this browser is reached at now, or null. */
export async function currentEndpoint(): Promise<string | null> {
  return (await (await manager()).getSubscription())?.endpoint ?? null;
}

/** Subscribes this browser to this server's key: the subscription it has when it is of that key,
 * a new one otherwise. */
export async function subscribe(serverKey: string): Promise<PushAddress> {
  const push = await manager();
  const kept = await push.getSubscription();
  if (kept && toText(kept.options.applicationServerKey) !== serverKey)
    await kept.unsubscribe();
  const subscription = await push.subscribe({
    userVisibleOnly: true,
    applicationServerKey: toBytes(serverKey),
  });
  return {
    endpoint: subscription.endpoint,
    p256dh: toText(subscription.getKey("p256dh")),
    auth: toText(subscription.getKey("auth")),
  };
}

/** This browser cannot be reached any more, whoever has its address. */
export async function unsubscribe(): Promise<void> {
  await (await (await manager()).getSubscription())?.unsubscribe();
}

const KEY = "jobapp.notifications";

/** For whom notifications are on in this browser. */
export interface TurnedOn {
  user: string;
  device: string;
  endpoint: string;
  serverKey: string;
  /** Their session ended here since: the next one turns them on again. */
  ended?: boolean;
}

export function turnedOn(): TurnedOn | null {
  try {
    const kept = JSON.parse(
      window.localStorage.getItem(KEY) ?? "null",
    ) as Partial<TurnedOn> | null;
    return typeof kept?.user === "string" ? (kept as TurnedOn) : null;
  } catch {
    return null;
  }
}

/** Null forgets it. Without storage, notifications stay on until the session ends. */
export function keepTurnedOn(on: TurnedOn | null): void {
  try {
    if (on) window.localStorage.setItem(KEY, JSON.stringify(on));
    else window.localStorage.removeItem(KEY);
  } catch {
    // Storage is off or full.
  }
}
