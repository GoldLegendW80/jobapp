import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";

import { formatDateTime } from "@/lib/format";
import { admin, fakeSession, member } from "@/test/auth";
import { phoneScreen } from "@/test/media";
import { renderApp } from "@/test/render";
import { makeSearch } from "@/test/searches";
import { server } from "@/test/server";

const TABS = ["Overview", "Jobs", "Discover", "Applications", "Activity"];
const SIDEBAR = [
  "Overview",
  "Jobs",
  "Discover",
  "Applications",
  "Activity",
  "Profile",
  "Settings",
];

const mainNav = () => screen.getByRole("navigation", { name: "Main" });
const tabs = () =>
  within(mainNav())
    .getAllByRole("link")
    .map((link) => link.textContent);

async function openAccountMenu(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole("button", { name: /^Account menu/ }));
  return screen.findByRole("menu");
}

async function openJobs(path = "/jobs") {
  const app = renderApp(path);
  await screen.findByRole("heading", { level: 1, name: "Jobs" });
  return app;
}

describe("the shell on a wide screen", () => {
  it("keeps the main navigation in the sidebar, in its two groups, with no bottom bar", async () => {
    fakeSession(member);
    await openJobs();
    expect(screen.getAllByRole("navigation", { name: "Main" })).toHaveLength(1);
    expect(
      within(screen.getByRole("banner")).queryByRole("navigation"),
    ).not.toBeInTheDocument();
    expect(tabs()).toEqual(SIDEBAR);
    expect(
      within(
        within(mainNav()).getByRole("group", { name: "Search" }),
      ).getAllByRole("link"),
    ).toHaveLength(5);
    expect(
      within(
        within(mainNav()).getByRole("group", { name: "You" }),
      ).getAllByRole("link"),
    ).toHaveLength(2);
    expect(
      screen
        .getByRole("main")
        .parentElement?.style.getPropertyValue("--bottom-bar"),
    ).toBe("");
  });

  it("has Activity in the main navigation, one Settings entry with Admin in its tabs, and nothing of the sidebar in the account menu", async () => {
    fakeSession(admin);
    const user = userEvent.setup();
    await openJobs();
    expect(tabs()).toEqual(SIDEBAR);
    expect(
      within(mainNav()).getByRole("link", { name: "Settings" }),
    ).toHaveAttribute("href", "/settings");
    expect(
      within(mainNav()).getByRole("link", { name: "Activity" }),
    ).toHaveAttribute("href", "/activity");
    const menu = await openAccountMenu(user);
    expect(
      within(menu).queryByRole("menuitem", { name: "Activity" }),
    ).not.toBeInTheDocument();
    expect(
      within(menu).queryByRole("menuitem", { name: "Admin" }),
    ).not.toBeInTheDocument();
    expect(
      within(menu).queryByRole("menuitem", { name: "Account" }),
    ).not.toBeInTheDocument();
    // One link per destination: the sidebar holds Profile and Settings on a wide screen.
    expect(
      within(menu).queryByRole("menuitem", { name: "Settings" }),
    ).not.toBeInTheDocument();
    expect(
      within(menu).queryByRole("menuitem", { name: "Profile" }),
    ).not.toBeInTheDocument();
    expect(
      within(menu).getByRole("menuitem", { name: "Sign out" }),
    ).toBeVisible();
  });

  it("opens the workflow runs from Activity", async () => {
    fakeSession(member);
    const user = userEvent.setup();
    const { location } = await openJobs();
    await user.click(within(mainNav()).getByRole("link", { name: "Activity" }));
    await waitFor(() => {
      expect(location()).toBe("/activity");
    });
    expect(
      await screen.findByRole("heading", { level: 1, name: "Activity" }),
    ).toBeInTheDocument();
  });

  it("shows how many workflow runs are under way after Activity, in the link's name", async () => {
    fakeSession(member);
    server.use(
      http.get("*/api/activity/count", () =>
        HttpResponse.json({ under_way: 2 }),
      ),
    );
    await openJobs();
    const activity = await within(mainNav()).findByRole("link", {
      name: /^Activity\s*,\s*2 under way$/,
    });
    expect(activity).toHaveAttribute("href", "/activity");
    expect(within(activity).getByText("2")).toBeVisible();
  });

  it("shows no count on Activity when no run is under way", async () => {
    fakeSession(member);
    let read = false;
    server.use(
      http.get("*/api/activity/count", () => {
        read = true;
        return HttpResponse.json({ under_way: 0 });
      }),
    );
    await openJobs();
    await waitFor(() => {
      expect(read).toBe(true);
    });
    const activity = within(mainNav()).getByRole("link", { name: "Activity" });
    expect(activity).toHaveTextContent(/^Activity$/);
  });

  it("fills the window with the frame, whose panel scrolls the page, and keeps the panel and the focus across pages", async () => {
    fakeSession(member);
    const user = userEvent.setup();
    await openJobs();
    const panel = screen.getByRole("main").parentElement!;
    expect(panel).toHaveAttribute("data-scroll-panel");
    expect(panel).toHaveClass(
      "relative",
      "overflow-y-auto",
      "rounded-[1.375rem]",
    );
    // The frame is the window's height exactly, so the window never scrolls.
    expect(panel.parentElement).toHaveClass("h-dvh", "frame-inset");
    expect(panel.parentElement).not.toHaveClass("min-h-dvh");
    panel.scrollTop = 1200;
    const activity = within(mainNav()).getByRole("link", { name: /^Activity/ });
    await user.click(activity);
    await screen.findByRole("heading", { level: 1, name: "Activity" });
    expect(screen.getByRole("main").parentElement).toBe(panel);
    expect(panel.scrollTop).toBe(0);
    expect(activity).toHaveFocus();
  });

  it.each(["/settings/search", "/settings/account", "/admin/agents"])(
    "keeps Settings current on %s, one of its tabs",
    async (path) => {
      fakeSession(admin);
      server.use(
        http.get("*/api/admin/agents", () =>
          HttpResponse.json({ items: [], categories: [] }),
        ),
      );
      renderApp(path);
      const nav = await screen.findByRole("navigation", { name: "Main" });
      const link = within(nav).getByRole("link", { name: "Settings" });
      await waitFor(() => {
        expect(link).toHaveAttribute("aria-current", "page");
      });
      for (const name of ["Jobs", "Profile"])
        expect(within(nav).getByRole("link", { name })).not.toHaveAttribute(
          "aria-current",
        );
    },
  );
});

describe("the shell on a phone", () => {
  it("shows a bottom tab bar with five pages, and no navigation or sidebar in the header", async () => {
    phoneScreen();
    fakeSession(admin);
    await openJobs();
    const banner = screen.getByRole("banner");
    expect(within(banner).queryByRole("navigation")).not.toBeInTheDocument();
    // The mark is no link: Overview, in the tab bar, is the way home.
    expect(within(banner).getByText("jobapp")).toBeVisible();
    expect(
      within(banner).queryByRole("link", { name: "jobapp" }),
    ).not.toBeInTheDocument();
    expect(
      within(banner).getByRole("button", { name: /^Account menu/ }),
    ).toBeVisible();
    expect(screen.getAllByRole("navigation", { name: "Main" })).toHaveLength(1);
    expect(banner).not.toContainElement(mainNav());
    // Settings (with Admin in its tabs) is in the account menu on a phone, never in the bar; no sidebar.
    expect(tabs()).toEqual(TABS);
    expect(
      screen.queryByRole("searchbox", { name: "Search jobs" }),
    ).not.toBeInTheDocument();
  });

  it("marks the current page in the bar, and moves it on a tap", async () => {
    phoneScreen();
    fakeSession(member);
    const user = userEvent.setup();
    const { location } = await openJobs();
    const link = (name: string) =>
      within(mainNav()).getByRole("link", { name });
    expect(link("Jobs")).toHaveAttribute("aria-current", "page");
    for (const name of ["Overview", "Discover", "Applications"])
      expect(link(name)).not.toHaveAttribute("aria-current");
    await user.click(link("Overview"));
    await waitFor(() => {
      expect(location()).toBe("/overview");
    });
    // The bar moves when the Overview has loaded (pages are lazy; the old page stays till then).
    await waitFor(() => {
      expect(link("Overview")).toHaveAttribute("aria-current", "page");
    });
    expect(link("Jobs")).not.toHaveAttribute("aria-current");
  });

  it("keeps the Applications count and the needs you dot in the bar, in the link's name", async () => {
    phoneScreen();
    fakeSession(member);
    server.use(
      http.get("*/api/apply/queue/count", () =>
        HttpResponse.json({ waiting_on_you: 3, needs_you: 1 }),
      ),
    );
    await openJobs();
    const applications = await within(mainNav()).findByRole("link", {
      name: /^Applications\s*,\s*3 waiting for you\s*,\s*1 needs you$/,
    });
    expect(applications).toHaveAttribute("href", "/applications");
    expect(within(applications).getByText("3")).toBeVisible();
    expect(
      within(applications).getByTestId("needs-you-dot"),
    ).toBeInTheDocument();
  });

  it("keeps the Activity count in the bar, in the link's name", async () => {
    phoneScreen();
    fakeSession(member);
    server.use(
      http.get("*/api/activity/count", () =>
        HttpResponse.json({ under_way: 1 }),
      ),
    );
    await openJobs();
    const activity = await within(mainNav()).findByRole("link", {
      name: /^Activity\s*,\s*1 under way$/,
    });
    expect(activity).toHaveAttribute("href", "/activity");
    expect(within(activity).getByText("1")).toBeVisible();
  });

  it("puts Activity in the bar and, for an admin too, only Settings in the account menu", async () => {
    phoneScreen();
    fakeSession(admin);
    const user = userEvent.setup();
    await openJobs();
    expect(
      within(mainNav()).getByRole("link", { name: "Activity" }),
    ).toHaveAttribute("href", "/activity");
    const menu = await openAccountMenu(user);
    expect(
      within(menu).queryByRole("menuitem", { name: "Activity" }),
    ).not.toBeInTheDocument();
    expect(
      within(menu).queryByRole("menuitem", { name: "Admin" }),
    ).not.toBeInTheDocument();
    expect(
      within(menu).getByRole("menuitem", { name: "Settings" }),
    ).toHaveAttribute("href", "/settings");
  });

  it("shows no Admin to a member", async () => {
    phoneScreen();
    fakeSession(member);
    const user = userEvent.setup();
    await openJobs();
    const menu = await openAccountMenu(user);
    expect(
      within(menu).getByRole("menuitem", { name: "Settings" }),
    ).toHaveAttribute("href", "/settings");
    // Profile left the bar for the Overview: the account menu holds it on a phone.
    expect(
      within(menu).getByRole("menuitem", { name: "Profile" }),
    ).toHaveAttribute("href", "/profile");
    expect(
      within(menu).queryByRole("menuitem", { name: "Admin" }),
    ).not.toBeInTheDocument();
  });

  it("reaches the skip link, the header, then the bar before the page", async () => {
    phoneScreen();
    fakeSession(member);
    const user = userEvent.setup();
    await openJobs();
    const order: string[] = [];
    for (let i = 0; i < 3 + TABS.length; i += 1) {
      await user.tab();
      const focused = document.activeElement as HTMLElement;
      order.push(focused.getAttribute("aria-label") ?? focused.textContent);
    }
    expect(order).toEqual([
      "Skip to content",
      "Theme, as the system",
      expect.stringMatching(/^Account menu/),
      ...TABS,
    ]);
    // The skip link goes past the bar, to the page.
    expect(
      screen.getByRole("link", { name: "Skip to content" }),
    ).toHaveAttribute("href", "#main");
  });

  it("leaves the window to scroll the page, as before the frame", async () => {
    phoneScreen();
    fakeSession(member);
    await openJobs();
    const panel = screen.getByRole("main").parentElement!;
    expect(panel).not.toHaveAttribute("data-scroll-panel");
    expect(panel).not.toHaveClass("overflow-y-auto");
    expect(panel.parentElement).toHaveClass("min-h-dvh");
  });

  it("keeps the page clear of the bar, safe area included", async () => {
    phoneScreen();
    fakeSession(member);
    await openJobs();
    const frame = screen.getByRole("main").parentElement!;
    expect(frame.style.getPropertyValue("--bottom-bar")).toContain(
      "env(safe-area-inset-bottom)",
    );
    expect(frame.className).toContain("pb-(--bottom-bar)");
  });
});

describe("the sidebar", () => {
  it("searches postings: the words open the Jobs list, which asks for them", async () => {
    fakeSession(member);
    const asked: (string | null)[] = [];
    server.use(
      http.get("*/api/jobs", ({ request }) => {
        asked.push(new URL(request.url).searchParams.get("q"));
      }),
    );
    const user = userEvent.setup();
    const { location } = renderApp("/activity");
    await screen.findByRole("heading", { level: 1, name: "Activity" });
    const search = screen.getByRole("searchbox", { name: "Search jobs" });
    await user.type(search, "  data engineer {Enter}");
    await waitFor(() => {
      expect(location()).toBe("/jobs?q=data+engineer");
    });
    await waitFor(() => {
      expect(asked).toContain("data engineer");
    });
    expect(search).toHaveValue("");
  });

  it("reaches the search with Ctrl K or Command K", async () => {
    fakeSession(member);
    const user = userEvent.setup();
    await openJobs();
    const search = screen.getByRole("searchbox", { name: "Search jobs" });
    expect(search).not.toHaveFocus();
    await user.keyboard("{Control>}k{/Control}");
    expect(search).toHaveFocus();
    search.blur();
    await user.keyboard("{Meta>}k{/Meta}");
    expect(search).toHaveFocus();
  });

  it("shows the search that runs next, the earliest of those scheduled", async () => {
    fakeSession(member);
    const schedule = (next_run: string | null, active = true) => ({
      enabled: true,
      days: ["monday"],
      times: ["09:30"],
      timezone: "Europe/Paris",
      active,
      next_run,
    });
    server.use(
      http.get("*/api/jobs/searches", () =>
        HttpResponse.json({
          items: [
            makeSearch(
              "main",
              "Main search",
              {},
              {
                schedule: schedule("2026-12-03T08:30:00Z"),
              },
            ),
            makeSearch(
              "s1",
              "Remote roles",
              {},
              {
                schedule: schedule("2026-12-01T08:30:00Z"),
              },
            ),
            makeSearch(
              "s2",
              "Paused search",
              {},
              {
                schedule: schedule("2026-11-30T08:30:00Z", false),
              },
            ),
          ],
          running_sweep_id: null,
        }),
      ),
    );
    const user = userEvent.setup();
    await openJobs();
    const card = await screen.findByRole("region", { name: "Next search" });
    expect(card).toHaveTextContent("Remote roles");
    expect(card).toHaveTextContent(formatDateTime("2026-12-01T08:30:00Z"));
    // Its button opens that search's own schedule, in place.
    await user.click(
      within(card).getByRole("button", {
        name: "Change the schedule of Remote roles",
      }),
    );
    expect(
      await screen.findByRole("dialog", { name: /Remote roles/ }),
    ).toBeVisible();
  });

  it("says when no search is scheduled", async () => {
    fakeSession(member);
    const user = userEvent.setup();
    await openJobs();
    const card = await screen.findByRole("region", { name: "Next search" });
    expect(card).toHaveTextContent("None scheduled");
    // With none scheduled, its button opens the main search's schedule.
    await user.click(
      within(card).getByRole("button", { name: "Schedule a search" }),
    );
    expect(
      await screen.findByRole("dialog", { name: /Automatic search/ }),
    ).toBeVisible();
  });

  it("marks Overview current on the Overview, where the brand leads", async () => {
    fakeSession(member);
    renderApp("/overview");
    expect(
      await screen.findByRole("heading", { level: 1, name: /^Welcome back/ }),
    ).toBeInTheDocument();
    expect(
      within(mainNav()).getByRole("link", { name: "Overview" }),
    ).toHaveAttribute("aria-current", "page");
    expect(
      screen.queryByRole("link", { name: "jobapp" }),
    ).not.toBeInTheDocument();
  });
});

describe("the theme switch", () => {
  it("pins dark or light, keeps it for the next visit, and follows the system again", async () => {
    fakeSession(member);
    const user = userEvent.setup();
    await openJobs();
    const root = document.documentElement;
    await user.click(
      screen.getByRole("button", { name: "Theme, as the system" }),
    );
    await user.click(
      await screen.findByRole("menuitemradio", { name: "Dark" }),
    );
    expect(root).toHaveAttribute("data-theme", "dark");
    expect(window.localStorage.getItem("jobapp.theme")).toBe("dark");
    await user.click(screen.getByRole("button", { name: "Theme, dark" }));
    await user.click(
      await screen.findByRole("menuitemradio", { name: "As the system" }),
    );
    expect(root).not.toHaveAttribute("data-theme");
    expect(window.localStorage.getItem("jobapp.theme")).toBeNull();
  });
});
