/**
 * The installed app: the service worker (pwa/service-worker.ts), the browser's offer to install,
 * whether this page is older than the version the server has, and the page a notification opens.
 * (src/lib/push.ts has the browser's side of turning notifications on.) React reads it through
 * src/hooks/use-pwa.ts.
 */

/** Chromium's event, which TypeScript's DOM library does not have. */
export interface InstallPromptEvent extends Event {
  prompt: () => Promise<unknown>;
}

export interface PwaState {
  /** A newer version of the app is on the device: a reload opens it. */
  updateReady: boolean;
  /** The browser offers to install the app, and waits for the person to ask. */
  installPrompt: InstallPromptEvent | null;
  /** The app was installed while this page was open. */
  justInstalled: boolean;
}

let state: PwaState = {
  updateReady: false,
  installPrompt: null,
  justInstalled: false,
};
const listeners = new Set<() => void>();

function set(change: Partial<PwaState>): void {
  state = { ...state, ...change };
  for (const listener of [...listeners]) listener();
}

export function pwaState(): PwaState {
  return state;
}

export function onPwaChange(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Opens the browser's own install question. It can be asked once per offer. */
export async function askToInstall(): Promise<void> {
  const offer = state.installPrompt;
  if (!offer) return;
  set({ installPrompt: null });
  await offer.prompt();
}

/** Keeps the browser's offer for the app's own Install button. Called before the first render. */
export function watchInstall(): void {
  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    set({ installPrompt: event as InstallPromptEvent });
  });
  window.addEventListener("appinstalled", () => {
    set({ installPrompt: null, justInstalled: true });
  });
}

/** The entry script of this page: its name changes with every version of the app. */
function ownEntry(): string | null {
  return (
    document.querySelector('script[type="module"][src]')?.getAttribute("src") ??
    null
  );
}

/** The service worker says which version is the newest: this page is that one, or older. */
export function heardVersion(data: unknown): void {
  if (typeof data !== "object" || data === null) return;
  const { type, entry } = data as { type?: unknown; entry?: unknown };
  if (type === "version" && typeof entry === "string" && entry !== ownEntry())
    set({ updateReady: true });
}

let opener: ((path: string) => void) | null = null;

/** Who opens the page of a notification the person clicked. Returns how to stop. */
export function onOpenPage(open: (path: string) => void): () => void {
  opener = open;
  return () => {
    if (opener === open) opener = null;
  };
}

/** The service worker asks this window to open a page: done without a reload, and answered, or
 * the worker opens a window of its own. */
export function heardOpen(data: unknown, port: MessagePort | undefined): void {
  if (typeof data !== "object" || data === null) return;
  const { type, path } = data as { type?: unknown; path?: unknown };
  if (type !== "open" || typeof path !== "string" || !opener) return;
  if (!/^\/(?![/\\])/.test(path)) return;
  port?.postMessage("opened");
  opener(path);
}

const UPDATE_CHECK_MS = 60 * 60 * 1000;

/** Production only: the development server's files are not hashed. */
export function startServiceWorker(): void {
  if (!("serviceWorker" in navigator)) return;
  const { serviceWorker } = navigator;
  serviceWorker.addEventListener("message", (event) => {
    heardVersion(event.data);
    heardOpen(event.data, event.ports[0]);
  });
  serviceWorker.startMessages();
  window.addEventListener("load", () => {
    void register(serviceWorker);
  });
}

async function register(container: ServiceWorkerContainer): Promise<void> {
  try {
    await container.register("/sw.js", { updateViaCache: "none" });
  } catch {
    // Refused (a private window, storage turned off): the app works without it.
    return;
  }
  // The browser looks for a new version on a page load only, and an installed app can stay open
  // for days: look again when the person comes back to it, once an hour at most.
  let checked = Date.now();
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState !== "visible") return;
    if (Date.now() - checked < UPDATE_CHECK_MS) return;
    checked = Date.now();
    container
      .getRegistration()
      .then((registration) => registration?.update())
      // Offline: the next time.
      .catch(() => undefined);
  });
}

/** The errors of lazy chunks that could not be loaded: gone from the server, or no network. */
const missingChunks = new WeakSet();

/**
 * Remembers which errors are a missing chunk. Nothing is reloaded here: the chunk may be a part of
 * a page (a font, a scene) that is caught, while the person is typing. The page that could not
 * open for want of its chunk reloads (src/app/page-failed.tsx).
 */
export function watchMissingChunks(): void {
  window.addEventListener("vite:preloadError", (event) => {
    missingChunks.add(event.payload);
  });
}

export function isMissingChunk(error: unknown): boolean {
  return error instanceof Error && missingChunks.has(error);
}

const RELOADED_KEY = "jobapp.reloaded-at";
const RELOAD_AGAIN_MS = 60 * 1000;

/**
 * Whether the app may reload the page by itself: not offline, and not twice within a minute. The
 * time of the last reload is written back as it is, so storage that is full counts as none.
 */
export function mayReload(): boolean {
  if (!navigator.onLine) return false;
  try {
    const last = Number(window.sessionStorage.getItem(RELOADED_KEY) ?? 0);
    keepReload(last);
    return Date.now() - last >= RELOAD_AGAIN_MS;
  } catch {
    // Without storage a reload could repeat for ever.
    return false;
  }
}

/** As many characters for no reload yet as for one. */
function keepReload(at: number): void {
  window.sessionStorage.setItem(RELOADED_KEY, String(at).padStart(13, "0"));
}

export function reloadOnce(reload: () => void): void {
  if (!mayReload()) return;
  keepReload(Date.now());
  reload();
}
