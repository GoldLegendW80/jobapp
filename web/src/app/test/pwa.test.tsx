import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { lazy, Suspense, type ReactNode } from "react";
import { createMemoryRouter, Outlet, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { applyTheme } from "@/app/layouts/theme";
import { PageFailed } from "@/app/page-failed";
import { LazyPart } from "@/components/blocks/lazy-part";
import { installWayOf } from "@/hooks/use-pwa";
import {
  askToInstall,
  heardOpen,
  heardVersion,
  pwaState,
  watchInstall,
  watchMissingChunks,
} from "@/lib/pwa";
import { createQueryClient } from "@/lib/query";
import { admin, fakeSession } from "@/test/auth";
import { renderApp } from "@/test/render";
import { server } from "@/test/server";

const IPHONE =
  "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1";
const MAC_SAFARI =
  "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Safari/605.1.15";
const MAC_CHROME =
  "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36";
const FIREFOX =
  "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:140.0) Gecko/20100101 Firefox/140.0";

function goOffline(offline: boolean) {
  vi.spyOn(navigator, "onLine", "get").mockReturnValue(!offline);
  act(() => {
    window.dispatchEvent(new Event(offline ? "offline" : "online"));
  });
}

function offerInstall() {
  const prompt = vi.fn(() => Promise.resolve());
  act(() => {
    window.dispatchEvent(
      Object.assign(new Event("beforeinstallprompt", { cancelable: true }), {
        prompt,
      }),
    );
  });
  return prompt;
}

watchInstall();
watchMissingChunks();
// Spends an offer a test left.
afterEach(async () => {
  await act(askToInstall);
});

describe("how a browser installs the app", () => {
  it.each([
    ["an iPhone", IPHONE, 5, "ios"],
    ["an iPad, which says it is a Mac", MAC_SAFARI, 5, "ios"],
    ["Safari on a Mac", MAC_SAFARI, 0, "mac"],
    ["Chrome on a Mac without an offer", MAC_CHROME, 0, "menu"],
    ["Firefox", FIREFOX, 0, "menu"],
  ] as const)("%s", (_, agent, touch, way) => {
    expect(installWayOf(agent, touch)).toBe(way);
  });

  it("the card asks the browser's own question once per offer", async () => {
    const user = userEvent.setup();
    fakeSession(admin);
    renderApp("/settings/account");
    const card = await screen.findByRole("region", { name: "Install jobapp" });
    expect(within(card).queryByRole("button")).toBeNull();
    const prompt = offerInstall();
    await user.click(within(card).getByRole("button", { name: "Install" }));
    expect(prompt).toHaveBeenCalledTimes(1);
    expect(within(card).queryByRole("button")).toBeNull();
  });

  it("the account menu leads to the card only where the app can be installed", async () => {
    const user = userEvent.setup();
    fakeSession(admin);
    renderApp("/overview");
    const menu = await screen.findByRole("button", { name: /^Account menu/ });
    await user.click(menu);
    expect(
      screen.queryByRole("menuitem", { name: "Install jobapp" }),
    ).toBeNull();
    offerInstall();
    expect(
      screen.getByRole("menuitem", { name: "Install jobapp" }),
    ).toHaveAttribute("href", "/settings/account#install");
  });
});

describe("offline", () => {
  it("is said on the page until the network is back", async () => {
    fakeSession(admin);
    renderApp("/overview");
    await screen.findByRole("heading", { level: 1, name: /^Welcome back/ });
    goOffline(true);
    expect(await screen.findByText("You are offline")).toBeInTheDocument();
    goOffline(false);
    expect(await screen.findByText("You are back online.")).toBeInTheDocument();
  });

  it("a session check that failed is made again by itself once back", async () => {
    let up = false;
    server.use(
      http.get("/api/auth/me", () =>
        up ? HttpResponse.json(null, { status: 401 }) : HttpResponse.error(),
      ),
    );
    vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
    const { location } = renderApp("/jobs");
    await screen.findByRole("heading", { level: 1, name: "You are offline" });
    up = true;
    goOffline(false);
    await screen.findByRole("button", { name: "Sign in" });
    expect(location()).toBe("/login?next=/jobs");
  });

  it("an action fails at once and is not kept to be sent later", () => {
    expect(createQueryClient().getDefaultOptions().mutations?.networkMode).toBe(
      "always",
    );
  });
});

describe("a new version", () => {
  beforeEach(() => {
    const script = document.createElement("script");
    script.type = "module";
    script.setAttribute("src", "/assets/index-now.js");
    document.head.append(script);
    return () => {
      script.remove();
    };
  });

  it("is offered only to a page of another version", async () => {
    heardVersion({ type: "version", entry: "/assets/index-now.js" });
    heardVersion({ type: "other", entry: "/assets/index-next.js" });
    heardVersion(null);
    expect(pwaState().updateReady).toBe(false);
    fakeSession(admin);
    renderApp("/overview");
    act(() => {
      heardVersion({ type: "version", entry: "/assets/index-next.js" });
    });
    expect(
      await screen.findByText("A new version of jobapp is ready"),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reload" })).toBeInTheDocument();
  });
});

describe("a page that fails", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
    // React, the router and jsdom print the errors these tests throw.
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    const quiet = (event: Event) => {
      event.preventDefault();
    };
    window.addEventListener("error", quiet);
    return () => {
      window.removeEventListener("error", quiet);
    };
  });

  /** A lazy part whose chunk is gone, as Vite says it: the event, then the same error thrown. */
  const gone = () =>
    lazy(() => {
      const payload = new TypeError("Failed to fetch dynamically imported");
      window.dispatchEvent(
        Object.assign(new Event("vite:preloadError"), { payload }),
      );
      return Promise.reject<{ default: () => null }>(payload);
    });

  function open(page: ReactNode) {
    const reload = vi.fn();
    const router = createMemoryRouter([
      {
        element: (
          <Suspense>
            <Outlet />
          </Suspense>
        ),
        errorElement: <PageFailed reload={reload} />,
        children: [{ path: "/", element: page }],
      },
    ]);
    const { unmount } = render(<RouterProvider router={router} />);
    return { reload, unmount };
  }

  it("for want of its code reloads once, then says so with a button", async () => {
    const Gone = gone();
    const first = open(<Gone />);
    await vi.waitFor(() => {
      expect(first.reload).toHaveBeenCalledTimes(1);
    });
    expect(screen.queryByRole("heading")).toBeNull();
    first.unmount();

    const again = open(<Gone />);
    await screen.findByRole("heading", {
      name: "This page could not be opened",
    });
    expect(again.reload).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Reload" }));
    expect(again.reload).toHaveBeenCalledTimes(1);
  });

  it("does not reload by itself offline", async () => {
    vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
    const Gone = gone();
    const { reload } = open(<Gone />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "A part of jobapp could not be loaded.",
    );
    expect(reload).not.toHaveBeenCalled();
  });

  it("says so with a button when the device's storage is full: a reload could not be counted", async () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("full", "QuotaExceededError");
    });
    const Gone = gone();
    const { reload } = open(<Gone />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "A part of jobapp could not be loaded.",
    );
    expect(reload).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Reload" }));
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("for another reason says so, with a button, and does not reload by itself", async () => {
    const Broken = (): ReactNode => {
      throw new Error("a bug");
    };
    const { reload } = open(<Broken />);
    await screen.findByRole("heading", {
      name: "This page could not be opened",
    });
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Something went wrong in jobapp.",
    );
    expect(reload).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Reload" }));
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("is not a part of it that is caught: the page stays, with what is typed", async () => {
    const Gone = gone();
    const { reload } = open(
      <>
        <input aria-label="Note" />
        <LazyPart failed={<p>The chart could not be loaded.</p>}>
          <Gone />
        </LazyPart>
      </>,
    );
    await userEvent.type(screen.getByLabelText("Note"), "half a sentence");
    await screen.findByText("The chart could not be loaded.");
    expect(screen.getByLabelText("Note")).toHaveValue("half a sentence");
    expect(reload).not.toHaveBeenCalled();
  });
});

it("a pinned theme colours the phone's status bar, the system's theme gives it back", () => {
  render(
    <>
      <meta name="theme-color" content="#151515" />
      <meta name="theme-color" content="#ffffff" data-panel="light" />
      <meta name="theme-color" content="#1e1e21" data-panel="dark" />
    </>,
  );
  const colours = () =>
    [...document.querySelectorAll("meta[name=theme-color]")].map((meta) =>
      meta.getAttribute("content"),
    );
  applyTheme("dark");
  expect(colours()).toEqual(["#151515", "#1e1e21", "#1e1e21"]);
  applyTheme("light");
  expect(colours()).toEqual(["#151515", "#ffffff", "#ffffff"]);
  applyTheme("system");
  expect(colours()).toEqual(["#151515", "#ffffff", "#1e1e21"]);
});

// Last: this page stays installed.
it("the card says when the app is installed", async () => {
  fakeSession(admin);
  renderApp("/settings/account");
  const card = await screen.findByRole("region", { name: "Install jobapp" });
  offerInstall();
  act(() => {
    window.dispatchEvent(new Event("appinstalled"));
  });
  expect(card).toHaveTextContent("jobapp is installed on this device.");
  expect(within(card).queryByRole("button")).toBeNull();
});

describe("the page of a notification the person clicked", () => {
  const ask = (path: unknown) => {
    const answer = vi.fn();
    act(() => {
      heardOpen({ type: "open", path }, {
        postMessage: answer,
      } as unknown as MessagePort);
    });
    return answer;
  };

  it("opens in this window, which answers the service worker", async () => {
    fakeSession(admin);
    const { location } = renderApp("/overview");
    await screen.findByRole("heading", { level: 1, name: /^Welcome back/ });
    expect(ask("/applications")).toHaveBeenCalledTimes(1);
    expect(
      await screen.findByRole("heading", { level: 1, name: "Applications" }),
    ).toBeVisible();
    for (const path of [
      "//example.org/",
      "/\\example.org",
      "https://example.org",
      4,
    ])
      expect(ask(path)).not.toHaveBeenCalled();
    expect(location()).toBe("/applications");
  });

  it("is left to the service worker when no page of the app is there", () => {
    expect(ask("/applications")).not.toHaveBeenCalled();
  });
});
