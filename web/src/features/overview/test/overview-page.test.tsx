import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  fakeEmptyOverview,
  fakeOverview,
  fakeOverviewDown,
  overviewQueue,
  overviewStopped,
  overviewRuns,
  overviewSweeps,
} from "@/design-system/fixtures/overview";
import { http, HttpResponse } from "msw";
import { fakeBulkApply } from "@/design-system/fixtures/shared-apply";
import { fakeApplication } from "@/test/apply";
import { queueItem } from "@/test/apply-queue";
import { fakeSession, member } from "@/test/auth";
import { renderApp } from "@/test/render";
import { server } from "@/test/server";

/** A separator dash: an em dash, an en dash, or a hyphen between spaces. */
const SEPARATOR = /[–—]| - /;
// Noon where the tests run, on a clock only Date reads: "today" never crosses midnight.
const NOW = new Date(2026, 10, 30, 12).getTime();

const region = (name: string) => screen.findByRole("region", { name });

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOW });
  fakeSession(member);
});

afterEach(() => {
  vi.useRealTimers();
});

describe("the Overview", () => {
  it("is the home: / leads there once signed in", async () => {
    fakeOverview(NOW);
    const { location } = renderApp("/");
    // The file's first render loads the page's code: longer than the default wait when busy.
    expect(
      await screen.findByRole(
        "heading",
        { level: 1, name: "Welcome back, Zoë" },
        { timeout: 15_000 },
      ),
    ).toBeVisible();
    expect(location()).toBe("/overview");
    expect(document.title).toMatch(/^Overview/);
  });

  it("offers Let the assistant apply on the row the api names (A37), one click from the home page", async () => {
    const stuck = queueItem(9, "needs_person", {
      title: "VIE software engineer",
      company: "Business France",
      mode: "review",
      needs: "submit_not_designated",
      offers_assistant: true,
    });
    fakeOverview(NOW, false, [stuck]);
    const asked: string[] = [];
    server.use(
      http.post("*/api/applications/:id/assistant", ({ params }) => {
        asked.push(String(params.id));
        return HttpResponse.json(
          fakeApplication("queued", { id: String(params.id) }),
        );
      }),
    );
    renderApp("/overview");
    const list = await screen.findByRole("list", { name: "What needs you" });
    const buttons = within(list).getAllByRole("button", {
      name: "Let the assistant apply: VIE software engineer at Business France",
    });
    expect(
      within(list).getByRole("link", { name: "VIE software engineer" }),
    ).toHaveAttribute("href", `/jobs/${stuck.posting_id}`);
    expect(buttons).toHaveLength(1);
    expect(list).toHaveTextContent(/nothing is sent before you do/);
    await userEvent.click(buttons[0]!);
    await waitFor(() => {
      expect(asked).toEqual([stuck.id]);
    });
  });

  it("says Resume on the row of an application that stopped because nobody came to a sign in, and leads to its posting (A36)", async () => {
    fakeOverview(NOW, true);
    renderApp("/overview");
    const list = await screen.findByRole("list", { name: "What needs you" });
    const [before, after] = overviewStopped(NOW).items;
    for (const item of [before!, after!]) {
      expect(
        await within(list).findByRole("link", {
          name: `Resume: ${item.title} at ${item.company}`,
        }),
      ).toHaveAttribute("href", `/jobs/${item.posting_id}`);
    }
    // A row that did not stop at a sign in keeps its word.
    expect(
      within(list).getByRole("link", { name: /^Sign in: / }),
    ).toBeInTheDocument();
  });

  it("shows first what needs the person, each with the button that leads to it", async () => {
    fakeOverview(NOW);
    renderApp("/overview");
    const list = await screen.findByRole("list", { name: "What needs you" });
    const [review, signIn, check] = overviewQueue(NOW);
    expect(
      within(list).getByRole("link", {
        name: `Review: ${review!.title} at ${review!.company}`,
      }),
    ).toHaveAttribute("href", `/jobs/${review!.posting_id}`);
    expect(
      within(list).getByRole("link", {
        name: `Sign in: ${signIn!.title} at ${signIn!.company}`,
      }),
    ).toHaveAttribute("href", `/jobs/${signIn!.posting_id}`);
    expect(
      within(list).getByRole("link", {
        name: `Check: ${check!.title} at ${check!.company}`,
      }),
    ).toHaveAttribute("href", `/jobs/${check!.posting_id}`);
    expect(
      await within(list).findByRole("link", {
        name: "See why Job search failed",
      }),
    ).toHaveAttribute("href", `/activity/runs/${overviewRuns(NOW)[0]!.id}`);
    // The run that succeeded the day before asks nothing.
    expect(within(list).getAllByRole("listitem")).toHaveLength(4);
  });

  it("reads What needs you and the main column before the scheduled searches and what is under way", async () => {
    fakeOverview(NOW);
    renderApp("/overview");
    const needs = await screen.findByRole("list", { name: "What needs you" });
    const matches = await region("Best matches");
    const rail = [
      await region("Scheduled searches"),
      await region("Applications under way"),
    ];
    const before = (a: Element, b: Element) =>
      Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
    expect(before(needs, matches)).toBe(true);
    for (const one of rail) {
      expect(before(needs, one)).toBe(true);
      expect(before(matches, one)).toBe(true);
    }
  });

  it("gives each key figure today's change and the list it counts", async () => {
    fakeOverview(NOW);
    renderApp("/overview");
    const figures = await screen.findByRole("region", { name: "Key figures" });
    const figure = (name: RegExp) =>
      within(figures).getByRole("link", { name });
    await waitFor(() => {
      expect(figure(/^Postings/)).toHaveTextContent(
        "Postings486+23found today",
      );
    });
    expect(figure(/^Postings/)).toHaveAttribute("href", "/jobs");
    await waitFor(() => {
      expect(figure(/^Open to apply/)).toHaveTextContent("212+9found today");
    });
    expect(figure(/^Open to apply/).getAttribute("href")).toContain(
      "application=none",
    );
    await waitFor(() => {
      expect(figure(/^Applications sent/)).toHaveTextContent("14+2sent today");
    });
    await waitFor(() => {
      expect(figure(/^Waiting for you/)).toHaveTextContent("3+1started today");
    });
    expect(figure(/^Waiting for you/)).toHaveAttribute("href", "/applications");
  });

  it("charts the last searches, lists the best matches by the score shown, the next search and what is under way", async () => {
    fakeOverview(NOW);
    renderApp("/overview");
    const searches = await region("Postings found per search");
    expect(
      await within(searches).findByRole("link", { name: "See the newest" }),
    ).toHaveAttribute("href", `/jobs?sweep=${overviewSweeps(NOW)[0]!.id}`);
    expect(
      within(searches).getByText("30 Nov: 96 found, 41 of which new"),
    ).toBeInTheDocument();

    const best = await screen.findByRole("list", { name: "Best matches" });
    const titles = within(best)
      .getAllByRole("listitem")
      .map(
        (item) =>
          within(item).getAllByText(/engineer|technician/i)[0]!.textContent,
      );
    expect(titles).toEqual([
      "Robotics software engineer",
      "Perception engineer",
      "Motion planning engineer",
      "Controls engineer, mobile robots",
      "Embedded software engineer",
    ]);
    expect(
      within(best).getByRole("link", {
        name: "Open Robotics software engineer at Example Robotics",
      }),
    ).toHaveAttribute("href", "/jobs/00000000-0000-4000-9000-000000000001");
    await waitFor(() => {
      expect(
        within(best).getByRole("button", {
          name: "Apply to Robotics software engineer at Example Robotics",
        }),
      ).toBeEnabled();
    });
    // The key figures lead to the lists: no card repeats them with a See all.
    expect(screen.queryByRole("link", { name: /^See all/ })).toBeNull();
    expect(screen.queryByRole("link", { name: /in Applications$/ })).toBeNull();
    expect(
      within(screen.getByRole("main"))
        .getAllByRole("link")
        .filter((link) => link.getAttribute("href") === "/applications"),
    ).toHaveLength(1);

    const next = await region("Scheduled searches");
    expect(await within(next).findByText("Main search")).toBeVisible();
    expect(within(next).getByText("Remote roles in Europe")).toBeVisible();

    const way = await screen.findByRole("list", {
      name: "Applications under way",
    });
    expect(within(way).getAllByRole("listitem")).toHaveLength(4);
    expect(
      within(way).getByRole("link", {
        name: /Perception engineer.*Writing documents/,
      }),
    ).toHaveAttribute("href", `/jobs/${overviewQueue(NOW)[3]!.posting_id}`);
    expect(document.body.textContent).not.toMatch(SEPARATOR);
  });

  it("applies to a match through the Jobs list's own confirmation", async () => {
    fakeOverview(NOW);
    fakeBulkApply();
    const user = userEvent.setup();
    renderApp("/overview");
    const apply = await screen.findByRole("button", {
      name: "Apply to Robotics software engineer at Example Robotics",
    });
    await waitFor(() => {
      expect(apply).toBeEnabled();
    });
    await user.click(apply);
    expect(await screen.findByRole("alertdialog")).toBeVisible();
  });

  it("opens the next search's schedule in place", async () => {
    fakeOverview(NOW);
    const user = userEvent.setup();
    renderApp("/overview");
    await user.click(
      await within(await region("Scheduled searches")).findByRole("button", {
        name: "Change the schedule of Main search",
      }),
    );
    expect(await screen.findByRole("dialog")).toBeVisible();
  });

  it("says how to begin on a new account, card by card", async () => {
    fakeEmptyOverview();
    renderApp("/overview");
    expect(await screen.findByText(/Nothing needs you now/)).toBeVisible();
    expect(await screen.findByText("No search has run yet")).toBeVisible();
    expect(
      within(await region("Postings found per search")).getByRole("link", {
        name: "Find jobs",
      }),
    ).toHaveAttribute("href", "/jobs?find=1");
    // The empty Best matches card keeps its sentence, not a second link to the same dialog.
    expect(screen.getAllByRole("link", { name: "Find jobs" })).toHaveLength(1);
    expect(await screen.findByText("No match to apply to yet")).toBeVisible();
    expect(await screen.findByText("Nothing under way")).toBeVisible();
    const next = await region("Scheduled searches");
    expect(await within(next).findByText("None scheduled")).toBeVisible();
    expect(
      within(next).getByRole("button", { name: "Schedule a search" }),
    ).toBeVisible();
  });

  it("says in each card what could not be read, with Retry, and keeps the others", async () => {
    fakeOverviewDown();
    renderApp("/overview");
    await waitFor(
      () => {
        expect(
          screen.getAllByRole("button", { name: "Retry" }).length,
        ).toBeGreaterThanOrEqual(5);
      },
      { timeout: 10_000 },
    );
    expect(
      within(await region("Postings found per search")).getByText(
        /Your searches could not be read/,
      ),
    ).toBeVisible();
    expect(
      within(await region("Best matches")).getByText(
        /Your postings could not be read/,
      ),
    ).toBeVisible();
    expect(
      within(await region("Scheduled searches")).getByText(
        /Your searches could not be read/,
      ),
    ).toBeVisible();
    const figures = await region("Key figures");
    await waitFor(
      () => {
        expect(within(figures).getAllByText("Not read")).toHaveLength(4);
      },
      { timeout: 10_000 },
    );
  });
});
