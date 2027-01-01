/**
 * The service worker of jobapp: it keeps the app's own files on the device, so the app opens
 * offline and starts fast. It never stores an answer of /api, nor an address a person opened:
 * a device holds no posting, CV or link of anyone.
 *
 * - A page load goes to the network first, so a deploy is picked up at once; without an answer in
 *   time, with a failing server or offline, the kept page (the same for every address) opens.
 * - Hashed files (/assets) come from the kept copy: their name changes with their content.
 * - A new version takes over as soon as it is installed. The files of the version that was active
 *   before it stay, so a page left open still finds its lazy chunks, and it is told which version
 *   is the newest (src/lib/pwa.ts offers to reload).
 *
 * It also shows the notifications the server sends (api/app/notifications) and opens the page each
 * one is about. Nothing of a notification is kept.
 *
 * pwa/precache-plugin.ts compiles this file to /sw.js at build time and puts PRECACHE before it.
 */
interface Precache {
  /** SHA-256 of index.html, in hex: the name of this version. */
  version: string;
  /** The entry script index.html loads: how a page knows whether it is this version. */
  entry: string;
  /** The hashed files kept at install. */
  assets: string[];
}
declare const PRECACHE: Precache;
declare const self: ServiceWorkerGlobalScope;

const PREFIX = "jobapp-";
const CACHE = PREFIX + PRECACHE.version.slice(0, 16);
/** Which version is active and which one was before it: their two cache names, nothing else. */
const RECORD = PREFIX + "versions";
const RECORD_KEY = "/versions";
/** One page for every address: the router reads the address itself. */
const SHELL = "/";
/** How long a page load waits for the network before the kept page opens. */
const NAVIGATION_MS = 4000;

self.addEventListener("install", (event) => {
  event.waitUntil(install());
  void self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(activate());
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin) return;
  if (request.mode === "navigate") {
    if (isPage(url.pathname)) event.respondWith(page(event));
  } else if (url.pathname.startsWith("/assets/")) {
    event.respondWith(asset(event));
  }
});

self.addEventListener("push", (event) => {
  event.waitUntil(notify(event.data));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(open(pathOf(event.notification.data)));
});

/** An address of the app itself: not the api, the live view, the health check or a file. */
function isPage(pathname: string): boolean {
  return (
    !/^\/(api|vnc|healthz)(\/|$)/.test(pathname) && !/\.\w+$/.test(pathname)
  );
}

async function install(): Promise<void> {
  const known = await caches.has(CACHE);
  try {
    const cache = await caches.open(CACHE);
    const shell = await fetch(SHELL, { cache: "no-store" });
    // Another version was deployed meanwhile: its own worker installs it.
    if ((await sha256(shell.clone())) !== PRECACHE.version)
      throw new Error("the page is not of this version");
    await Promise.all(
      PRECACHE.assets.map(async (path) => {
        // A file the last version had too is copied, not downloaded again.
        const response =
          (await caches.match(path, { ignoreVary: true })) ??
          (await fetch(path));
        if (!response.ok) throw new Error(`${path}: ${response.status}`);
        await cache.put(path, response);
      }),
    );
    await cache.put(SHELL, shell);
  } catch (error) {
    if (!known) await caches.delete(CACHE);
    throw error;
  }
}

async function sha256(response: Response): Promise<string> {
  const digest = await crypto.subtle.digest(
    "SHA-256",
    await response.arrayBuffer(),
  );
  return Array.from(new Uint8Array(digest), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");
}

async function activate(): Promise<void> {
  await dropOldVersions();
  await self.registration.navigationPreload.enable();
  await self.clients.claim();
  for (const client of await self.clients.matchAll({ type: "window" }))
    client.postMessage({ type: "version", entry: PRECACHE.entry });
}

/** Keeps this version and the one active before it, which is not always the last one installed: a
 * deploy can bring an older version back, and the browser can stop an install halfway. */
async function dropOldVersions(): Promise<void> {
  const others = (await caches.keys()).filter(
    (name) => name.startsWith(PREFIX) && name !== CACHE && name !== RECORD,
  );
  const previous = await recordActive(others.at(-1));
  // A newer version is being installed: its files are not old, and it cleans up in its turn.
  if (self.registration.installing ?? self.registration.waiting) return;
  await Promise.all(
    others
      .filter((name) => name !== previous)
      .map((name) => caches.delete(name)),
  );
}

interface ActiveVersions {
  current: string;
  previous?: string;
}

/** Writes that this version is active, and answers the one before it: `guess` without a record. */
async function recordActive(guess?: string): Promise<string | undefined> {
  const cache = await caches.open(RECORD);
  const kept = await cache.match(RECORD_KEY);
  const last = kept ? ((await kept.json()) as ActiveVersions) : null;
  // The same version activated again: the one before it has not changed.
  if (last?.current === CACHE) return last.previous;
  const now: ActiveVersions = {
    current: CACHE,
    previous: last?.current ?? guess,
  };
  try {
    await cache.put(RECORD_KEY, new Response(JSON.stringify(now)));
  } catch {
    // A full disk: no record is better than a wrong one.
    await caches.delete(RECORD);
  }
  return now.previous;
}

async function page(event: FetchEvent): Promise<Response> {
  const network = load(event);
  // Whatever answers first, the request is let finish.
  event.waitUntil(network.catch(() => undefined));
  const shell = async () => (await caches.open(CACHE)).match(SHELL);
  try {
    const response = await Promise.race([network, late()]);
    if (response && response.status < 500) return response;
    return (await shell()) ?? (await network);
  } catch (error) {
    const kept = await shell();
    if (kept) return kept;
    throw error;
  }
}

async function load(event: FetchEvent): Promise<Response> {
  const preloaded = (await event.preloadResponse) as Response | undefined;
  return preloaded ?? fetch(event.request);
}

function late(): Promise<undefined> {
  return new Promise((resolve) => {
    setTimeout(() => {
      resolve(undefined);
    }, NAVIGATION_MS);
  });
}

async function asset(event: FetchEvent): Promise<Response> {
  const kept = await caches.match(event.request, { ignoreVary: true });
  if (kept) return kept;
  const response = await fetch(event.request);
  if (response.status === 200) {
    const copy = response.clone();
    event.waitUntil(
      caches
        .open(CACHE)
        .then((cache) => cache.put(event.request, copy))
        // A full disk: the file is only not kept.
        .catch(() => undefined),
    );
  }
  return response;
}

/** How long an open window has to say that it opens the page, before a new one does. */
const ANSWER_MS = 1000;

/** Shows what the server sent. Always shows something: a browser takes the permission away from
 * an app that receives a message and stays silent. */
async function notify(data: PushMessageData | null): Promise<void> {
  const said = messageOf(data);
  const windows = await self.clients.matchAll({ type: "window" });
  // TypeScript's library does not know `renotify` yet.
  const options: NotificationOptions & { renotify: boolean } = {
    body: said.body,
    tag: said.tag,
    // One that takes the place of another of its tag is heard too.
    renotify: true,
    icon: "/icons/icon-192.png",
    badge: "/icons/badge.png",
    data: said.path,
    // The person is looking at the app: no sound on top.
    silent: windows.some((client) => client.visibilityState === "visible"),
  };
  await self.registration.showNotification(said.title, options);
}

interface Message {
  title: string;
  body: string;
  path: string;
  tag: string;
}

function messageOf(data: PushMessageData | null): Message {
  let said: Partial<Record<keyof Message, unknown>> = {};
  try {
    said = (data?.json() ?? {}) as typeof said;
  } catch {
    // Not a message of this version's server.
  }
  const text = (value: unknown, otherwise: string) =>
    typeof value === "string" && value ? value : otherwise;
  return {
    title: text(said.title, "jobapp"),
    body: text(said.body, "Open the app to see what is new."),
    path: text(said.path, SHELL),
    tag: text(said.tag, "jobapp"),
  };
}

/** An address of this app, whatever the message said. */
function pathOf(data: unknown): string {
  const { origin } = self.location;
  try {
    const url = new URL(typeof data === "string" ? data : SHELL, origin);
    if (url.origin === origin) return url.pathname + url.search + url.hash;
  } catch {
    // Not an address.
  }
  return SHELL;
}

/** Opens a page of the app in a window already open, without a reload; else in a new one. A
 * window is asked first: one the system put to sleep does not answer, and nothing can be opened
 * after a focus. */
async function open(path: string): Promise<void> {
  const windows = (await self.clients.matchAll({ type: "window" })).filter(
    // Not a frame inside a page.
    (one) => one.frameType !== "nested",
  );
  const client =
    windows.find((one) => one.visibilityState === "visible") ?? windows[0];
  if (client && (await opens(client, path))) await client.focus();
  else await self.clients.openWindow(path);
}

function opens(client: WindowClient, path: string): Promise<boolean> {
  return new Promise((resolve) => {
    const { port1, port2 } = new MessageChannel();
    port1.onmessage = () => {
      resolve(true);
    };
    setTimeout(() => {
      resolve(false);
    }, ANSWER_MS);
    client.postMessage({ type: "open", path }, [port2]);
  });
}
