import { act, screen, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { fakeActivityApi } from "@/design-system/fixtures/activity";
import { fakeSession, member } from "@/test/auth";
import { FakeEventSource } from "@/test/fake-event-source";
import { waitForOnFakeClock } from "@/test/clock";
import { renderApp } from "@/test/render";
import { server } from "@/test/server";

import { ACTIVITY_COUNT_POLL_MS, type WorkflowRun } from "../api/activity-api";

const READING: WorkflowRun = {
  id: "8b1e4c7a-2d5f-4a93-b6e0-9c3f1a7d5e28",
  workflow: "posting_reading",
  workflow_title: "Posting reading",
  doing: "Reading new postings",
  trigger: { kind: "recorded", words: "The reader's tick", node: "backlog" },
  subject: null,
  status: "running",
  created_at: "2026-12-14T09:00:00Z",
  started_at: "2026-12-14T09:00:00Z",
  finished_at: null,
  duration_s: null,
  agent_runs: 1,
};

/** Answers the count with the runs `now()` gives, and counts the reads of the count and list. */
function liveApi(now: () => WorkflowRun[]) {
  const reads = { count: 0, list: 0 };
  server.use(
    http.get("*/api/activity/count", () => {
      reads.count += 1;
      const runs = now();
      return HttpResponse.json({ under_way: runs.length, ended: [], runs });
    }),
    http.get("*/api/activity/runs", () => {
      reads.list += 1;
      return HttpResponse.json({ items: now() });
    }),
  );
  return reads;
}

function setVisibility(state: DocumentVisibilityState) {
  vi.spyOn(document, "visibilityState", "get").mockReturnValue(state);
  act(() => {
    document.dispatchEvent(new Event("visibilitychange", { bubbles: true }));
  });
}

const fake = () =>
  vi.useFakeTimers({
    toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval"],
  });

beforeEach(async () => {
  vi.stubGlobal("EventSource", FakeEventSource);
  // The lazy page's module loaded on the real clock, so the fake one waits only for answers.
  await import("../pages/activity-page");
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  FakeEventSource.reset();
});

describe("Activity, Running now", () => {
  it("shows a run that starts after the page loaded within 10 s, as the tab counts it, and drops it once it ends", async () => {
    fake();
    fakeSession(member);
    fakeActivityApi({ runs: [] });
    let running: WorkflowRun[] = [];
    liveApi(() => running);
    renderApp("/activity");
    await waitForOnFakeClock(
      () => {
        expect(screen.getByText("No activity yet")).toBeInTheDocument();
      },
      5,
      1_500,
    );

    running = [READING];
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ACTIVITY_COUNT_POLL_MS);
    });
    await waitForOnFakeClock(() => {
      expect(
        screen.getByRole("list", { name: "Runs running now" }),
      ).toBeInTheDocument();
    });
    const [row] = within(
      screen.getByRole("list", { name: "Runs running now" }),
    ).getAllByRole("link");
    // In plain words, never the agent's code name.
    expect(row).toHaveTextContent("Reading new postings");
    expect(row).toHaveTextContent("The reader's tick");
    expect(row).toHaveTextContent(/Since /);
    expect(row).toHaveAttribute("href", `/activity/runs/${READING.id}`);
    expect(document.body.textContent).not.toMatch(/posting_reader/);
    // The tab counts the same run.
    expect(
      screen.getAllByRole("link", { name: /Activity, 1 under way/ })[0],
    ).toBeInTheDocument();

    running = [];
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ACTIVITY_COUNT_POLL_MS);
    });
    await waitForOnFakeClock(() => {
      expect(
        screen.queryByRole("list", { name: "Runs running now" }),
      ).not.toBeInTheDocument();
    });
  });

  it("reads neither the count nor the list while the document is hidden", async () => {
    fake();
    fakeSession(member);
    fakeActivityApi({ runs: [] });
    const reads = liveApi(() => []);
    renderApp("/activity");
    await waitForOnFakeClock(
      () => {
        expect(screen.getByText("No activity yet")).toBeInTheDocument();
      },
      5,
      1_500,
    );
    setVisibility("hidden");
    const before = { ...reads };
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ACTIVITY_COUNT_POLL_MS * 4);
    });
    expect(reads).toEqual(before);
  });
});
