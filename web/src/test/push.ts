import { act } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { vi } from "vitest";

import type { Notifications } from "@/features/account/api/notifications-api";

import { noNotifications } from "./handlers";
import { server } from "./server";

const bytes = (text: string) => new TextEncoder().encode(text).buffer;
/** As the api writes a key. */
const key = (text: string) => btoa(text).replace(/=+$/, "");

export const SERVER_KEY = key("server key 1");
export const NEXT_SERVER_KEY = key("server key 22");

interface Subscription {
  endpoint: string;
  options: { applicationServerKey: ArrayBuffer };
  getKey: (name: string) => ArrayBuffer;
  unsubscribe: () => Promise<boolean>;
}

/** A browser that has notifications, which jsdom has not. A test file that uses it ends each test
 * with `vi.unstubAllGlobals()`. */
export function fakePush(permission: NotificationPermission = "default") {
  const browser = {
    permission,
    /** What the person answers to the browser's question. */
    answer: "granted" as NotificationPermission,
    subscription: null as Subscription | null,
    refuses: false,
    made: 0,
  };
  const push = {
    getSubscription: () => Promise.resolve(browser.subscription),
    subscribe: (options: { applicationServerKey: Uint8Array<ArrayBuffer> }) => {
      if (browser.refuses)
        return Promise.reject(new DOMException("no push service"));
      browser.subscription ??= {
        endpoint: `https://push.example.org/${(browser.made += 1)}`,
        options: { applicationServerKey: options.applicationServerKey.buffer },
        getKey: bytes,
        unsubscribe: () => {
          browser.subscription = null;
          return Promise.resolve(true);
        },
      };
      return Promise.resolve(browser.subscription);
    },
  };
  const registration = { pushManager: push };
  vi.stubGlobal("PushManager", vi.fn());
  vi.stubGlobal("Notification", {
    get permission() {
      return browser.permission;
    },
    requestPermission: () => {
      browser.permission = browser.answer;
      return Promise.resolve(browser.permission);
    },
  });
  vi.stubGlobal(
    "navigator",
    new Proxy(navigator, {
      has: (real, name) => name === "serviceWorker" || name in real,
      get: (real, name) => {
        if (name === "serviceWorker")
          return {
            getRegistration: () => Promise.resolve(registration),
            ready: Promise.resolve(registration),
          };
        const value: unknown = Reflect.get(real, name, real);
        return typeof value === "function"
          ? (value as (...all: unknown[]) => unknown).bind(real)
          : value;
      },
    }),
  );
  return browser;
}

/** The person comes back to the page, as after a visit to the browser's settings. */
export function comeBack() {
  act(() => {
    window.dispatchEvent(new Event("focus"));
  });
}

/** The api's side: who receives what, and every call that changes it. */
export function fakeNotifications(start: Partial<Notifications> = {}) {
  const state: Notifications & { calls: string[]; bodies: unknown[] } = {
    ...noNotifications,
    public_key: SERVER_KEY,
    ...start,
    calls: [],
    bodies: [],
  };
  const heard = async (request: Request) => {
    state.calls.push(`${request.method} ${new URL(request.url).pathname}`);
    if (request.method === "PUT") state.bodies.push(await request.json());
  };
  const gone = () => new HttpResponse(null, { status: 204 });
  server.use(
    http.get("*/api/me/notifications", () =>
      HttpResponse.json({
        public_key: state.public_key,
        kinds: state.kinds,
        devices: state.devices,
      }),
    ),
    http.put("*/api/me/notifications/devices", async ({ request }) => {
      await heard(request);
      state.devices = [
        device("here", { current: true }),
        ...state.devices.filter((one) => !one.current && one.id !== "here"),
      ];
      return HttpResponse.json({ id: "here" });
    }),
    http.delete("*/api/me/notifications/devices/:id", async (call) => {
      await heard(call.request);
      state.devices = state.devices.filter((one) => one.id !== call.params.id);
      return gone();
    }),
    http.post("*/api/me/notifications/devices/:id/test", async (call) => {
      await heard(call.request);
      return new HttpResponse(null, { status: 202 });
    }),
    http.put("*/api/me/notifications/kinds/:key", async (call) => {
      await heard(call.request);
      const { on } = state.bodies.at(-1) as { on: boolean };
      state.kinds = state.kinds.map((kind) =>
        kind.key === call.params.key ? { ...kind, on } : kind,
      );
      return gone();
    }),
  );
  return state;
}

export function device(
  id: string,
  change: Partial<Notifications["devices"][number]> = {},
): Notifications["devices"][number] {
  return {
    id,
    user_agent:
      "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Mobile Safari/537.36",
    current: false,
    created_at: "2026-11-02T08:00:00Z",
    sent_at: null,
    ...change,
  };
}
