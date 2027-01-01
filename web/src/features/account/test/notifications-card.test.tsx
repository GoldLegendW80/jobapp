import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { deviceName } from "@/features/account/helpers/device-name";
import { keepTurnedOn, turnedOn, type TurnedOn } from "@/lib/push";
import { admin, fakeSession, member } from "@/test/auth";
import {
  comeBack,
  device,
  fakeNotifications,
  fakePush,
  NEXT_SERVER_KEY,
  SERVER_KEY,
} from "@/test/push";
import { renderApp } from "@/test/render";
import { server } from "@/test/server";

const DEVICES = "/api/me/notifications/devices";
const IPHONE =
  "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1";

beforeEach(() => {
  window.localStorage.clear();
});
afterEach(() => {
  vi.unstubAllGlobals();
});

async function openCard() {
  const utils = renderApp("/settings/account#notifications");
  const card = within(
    await screen.findByRole("region", { name: "Notifications" }),
  );
  await waitFor(() => {
    expect(card.queryByText("Loading your notifications.")).toBeNull();
  });
  return { ...utils, card, user: userEvent.setup() };
}

describe("the Notifications card", () => {
  it("turns on with one click, tests, and turns off, in the browser and on the server", async () => {
    const session = fakeSession(admin);
    const browser = fakePush();
    const api = fakeNotifications();
    const { card, user, container } = await openCard();
    expect(card.queryByRole("switch")).toBeNull();
    await user.click(
      card.getByRole("button", { name: "Turn on notifications" }),
    );
    await card.findByText(/^On for this device/);
    expect(api.bodies).toEqual([
      {
        endpoint: "https://push.example.org/1",
        p256dh: "cDI1NmRo",
        auth: "YXV0aA",
      },
    ]);
    expect(turnedOn()).toEqual({
      user: session.user?.id,
      device: "here",
      endpoint: "https://push.example.org/1",
      serverKey: SERVER_KEY,
    });
    await user.click(card.getByRole("button", { name: "Send a test" }));
    expect(await card.findByRole("status")).toHaveTextContent(
      "The test arrives within about 10 seconds.",
    );
    expect(container.textContent).not.toMatch(/[–—]| - /);
    await user.click(
      card.getByRole("button", { name: "Turn off on this device" }),
    );
    await card.findByRole("button", { name: "Turn on notifications" });
    expect(browser.subscription).toBeNull();
    expect(turnedOn()).toBeNull();
    expect(api.calls).toEqual([
      `PUT ${DEVICES}`,
      `POST ${DEVICES}/here/test`,
      `DELETE ${DEVICES}/here`,
    ]);
  });

  it("says why it stays off when the person says no, then when the browser blocks it, until they allow it", async () => {
    fakeSession(admin);
    const browser = fakePush();
    const api = fakeNotifications();
    browser.answer = "default";
    const { card, user } = await openCard();
    const turnOn = { name: "Turn on notifications" };
    await user.click(card.getByRole("button", turnOn));
    expect(await card.findByRole("alert")).toHaveTextContent(/stay off/);
    browser.answer = "denied";
    await user.click(card.getByRole("button", turnOn));
    expect(await card.findByText(/This browser blocks/)).toBeVisible();
    expect(card.queryByRole("button", turnOn)).toBeNull();
    browser.permission = "granted";
    comeBack();
    expect(await card.findByRole("button", turnOn)).toBeVisible();
    expect(api.calls).toEqual([]);
  });

  it("says so when the browser or the server refuses", async () => {
    fakeSession(admin);
    const browser = fakePush();
    fakeNotifications();
    browser.refuses = true;
    const { card, user } = await openCard();
    const button = card.getByRole("button", { name: "Turn on notifications" });
    await user.click(button);
    expect(await card.findByRole("alert")).toHaveTextContent(
      /This browser could not turn notifications on/,
    );
    browser.refuses = false;
    server.use(
      http.put(`*${DEVICES}`, () =>
        HttpResponse.json({ detail: "Not this browser." }, { status: 422 }),
      ),
    );
    await user.click(button);
    await waitFor(() => {
      expect(card.getByRole("alert")).toHaveTextContent("Not this browser.");
    });
    expect(turnedOn()).toBeNull();
  });

  it.each([
    [
      "an iPhone outside the installed app",
      IPHONE,
      /add jobapp to your Home Screen/,
    ],
    [
      "a browser without notifications",
      "Old browser",
      /cannot show notifications/,
    ],
  ])("says what to do on %s", async (_, agent, words) => {
    vi.spyOn(navigator, "userAgent", "get").mockReturnValue(agent);
    fakeSession(admin);
    fakeNotifications();
    const { card } = await openCard();
    expect(card.getByText(words)).toBeVisible();
    expect(card.queryByRole("button")).toBeNull();
  });

  it("says that a server without a key cannot notify", async () => {
    fakeSession(admin);
    fakePush();
    fakeNotifications({ public_key: null });
    const { card } = await openCard();
    expect(card.getByText(/not set up on this server/)).toBeVisible();
  });

  it("changes a kind for every device, and removes another device", async () => {
    fakeSession(admin);
    const api = fakeNotifications({
      devices: [device("phone"), device("tablet", { user_agent: null })],
    });
    const { card, user } = await openCard();
    const searches = card.getByRole("switch", { name: "A job search ended" });
    expect(searches).toBeChecked();
    await user.click(searches);
    await waitFor(() => {
      expect(searches).not.toBeChecked();
      expect(searches).toBeEnabled();
    });
    await user.click(
      card.getByRole("button", { name: "Remove Chrome on Android" }),
    );
    await waitFor(() => {
      expect(card.getAllByRole("listitem")).toHaveLength(1);
    });
    expect(api.calls).toEqual([
      "PUT /api/me/notifications/kinds/searches",
      `DELETE ${DEVICES}/phone`,
    ]);
  });

  it("offers Retry when they could not be read", async () => {
    fakeSession(admin);
    fakePush();
    server.use(
      http.get("*/api/me/notifications", () =>
        HttpResponse.json({ detail: "no" }, { status: 500 }),
      ),
    );
    const { card, user } = await openCard();
    fakeNotifications({ public_key: null });
    await user.click(card.getByRole("button", { name: "Retry" }));
    expect(await card.findByText(/not set up on this server/)).toBeVisible();
  });
});

describe("a browser where notifications are on, at the next visit", () => {
  const on: TurnedOn = {
    user: admin.id,
    device: "here",
    endpoint: "https://push.example.org/1",
    serverKey: SERVER_KEY,
  };

  interface Change {
    user?: typeof admin;
    kept?: Partial<TurnedOn>;
    subscribed?: boolean;
    serverKey?: string;
    devices?: ReturnType<typeof device>[];
    permission?: NotificationPermission;
  }

  /** Turned on before, by the admin; then `change` happened. */
  async function visit(change: Change) {
    fakeSession(change.user ?? admin);
    const browser = fakePush(change.permission ?? "granted");
    const api = fakeNotifications({
      public_key: change.serverKey ?? SERVER_KEY,
      devices: change.devices ?? [device("here", { current: true })],
    });
    const push = (await navigator.serviceWorker.ready).pushManager;
    if (change.subscribed !== false)
      await push.subscribe({
        userVisibleOnly: true,
        applicationServerKey: new TextEncoder().encode("server key 1"),
      });
    keepTurnedOn({ ...on, ...change.kept });
    const read = vi.fn();
    server.events.on("response:mocked", ({ request }) => {
      if (request.url.endsWith("/api/me/notifications")) read();
    });
    renderApp("/settings/applications");
    await screen.findByRole("heading", { level: 1, name: "Settings" });
    return { browser, api, read };
  }

  it("asks nothing of the server when nothing changed", async () => {
    const { api, read, browser } = await visit({});
    await waitFor(() => {
      expect(read).toHaveBeenCalled();
    });
    expect(api.calls).toEqual([]);
    expect(browser.subscription).not.toBeNull();
    expect(turnedOn()).toEqual(on);
  });

  it.each<[string, Change, number]>([
    ["the person signed in again", { devices: [], kept: { ended: true } }, 1],
    ["their session is another one", { devices: [device("here")] }, 1],
    ["the browser lost its address", { subscribed: false, devices: [] }, 1],
    [
      "the server has a new key",
      { serverKey: NEXT_SERVER_KEY, devices: [] },
      2,
    ],
  ])("tells the server again when %s", async (_, change, address) => {
    const { api } = await visit(change);
    await waitFor(() => {
      expect(api.calls).toEqual([`PUT ${DEVICES}`]);
    });
    expect(api.bodies).toEqual([
      expect.objectContaining({
        endpoint: `https://push.example.org/${address}`,
      }),
    ]);
    await waitFor(() => {
      expect(turnedOn()).toEqual({
        ...on,
        endpoint: `https://push.example.org/${address}`,
        serverKey: change.serverKey ?? SERVER_KEY,
      });
    });
  });

  it.each([
    ["the person removed this browser from another one", { devices: [] }],
    ["somebody else signs in here", { user: member, devices: [] }],
  ])("turns them off here when %s", async (_, change) => {
    const { api, browser } = await visit(change);
    await waitFor(() => {
      expect(turnedOn()).toBeNull();
    });
    expect(browser.subscription).toBeNull();
    expect(api.calls).toEqual([]);
  });

  it("does nothing while the browser blocks them", async () => {
    const { api, read } = await visit({ permission: "denied", devices: [] });
    expect(read).not.toHaveBeenCalled();
    expect(api.calls).toEqual([]);
    expect(turnedOn()).toEqual(on);
  });

  it("remembers that the session ended, so the next sign in turns them on again", async () => {
    fakeSession(null);
    fakePush("granted");
    keepTurnedOn(on);
    renderApp("/login");
    await waitFor(() => {
      expect(turnedOn()).toEqual({ ...on, ended: true });
    });
  });
});

describe("the name of a device", () => {
  it.each([
    [IPHONE, "Safari on iPhone"],
    [
      "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148",
      "iPhone",
    ],
    [
      "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36 Edg/140.0.0.0",
      "Edge on Windows",
    ],
    [
      "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0",
      "Firefox on Linux",
    ],
    [null, "Another browser"],
  ])("%s", (agent, name) => {
    expect(deviceName(agent)).toBe(name);
  });
});
