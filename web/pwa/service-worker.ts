/**
 * The service worker of jobapp: it keeps the app's own files on the device, so the app opens
 * offline and starts fast. It never stores an answer of /api, nor an address a person opened:
 * a device holds no posting, CV or link of anyone.
 *
 * - A page load goes to the network first, so a deploy is picked up at once; without an answer in
 *   time, with a failing server or offline, the kept page (the same for every address) opens.
 * - Hashed files (/assets) come from the kept copy: their name changes with their content.
 * - A new version takes over as soon as it is installed. The files of the version before stay, so
 *   a page left open still finds its lazy chunks, and it is told which version is the newest
 *   (src/lib/pwa.ts offers to reload).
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
  // The oldest first: this version stays, and the one before it.
  const others = (await caches.keys()).filter(
    (name) => name.startsWith(PREFIX) && name !== CACHE,
  );
  await Promise.all(others.slice(0, -1).map((name) => caches.delete(name)));
  await self.registration.navigationPreload.enable();
  await self.clients.claim();
  for (const client of await self.clients.matchAll({ type: "window" }))
    client.postMessage({ type: "version", entry: PRECACHE.entry });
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
