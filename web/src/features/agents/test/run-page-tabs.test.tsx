import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  LONG_LOG,
  LONG_RUN,
  LONG_RUN_ID,
  fakeActivityApi,
} from "@/design-system/fixtures/activity";
import { fakeSession, member } from "@/test/auth";
import { FakeEventSource } from "@/test/fake-event-source";
import { renderApp } from "@/test/render";

beforeEach(() => {
  vi.stubGlobal("EventSource", FakeEventSource);
});

afterEach(() => {
  vi.unstubAllGlobals();
  FakeEventSource.reset();
});

const tab = (name: string) => screen.getByRole("tab", { name });

describe("a run's log and graph, one tab each", () => {
  it("opens the step's log, keeps the graph one click away, and opens the log of a step clicked", async () => {
    fakeSession(member);
    fakeActivityApi({ detail: LONG_RUN, step: { steps: LONG_LOG } });
    const user = userEvent.setup();
    renderApp(`/activity/runs/${LONG_RUN_ID}`);

    await screen.findByRole("searchbox", { name: "Filter the log" });
    expect(
      within(screen.getByRole("tablist", { name: "Views of this run" }))
        .getAllByRole("tab")
        .map((one) => one.textContent),
    ).toEqual(["Step log", "Workflow graph"]);
    expect(tab("Step log")).toHaveAttribute("aria-selected", "true");
    // The summary and the steps sit beside the tabs, whatever tab is open.
    expect(screen.getByText("Triggered by")).toBeInTheDocument();
    const steps = screen.getByRole("list", { name: "Steps of this run" });
    expect(within(steps).getAllByRole("listitem")).toHaveLength(24);

    await user.click(tab("Workflow graph"));
    expect(tab("Workflow graph")).toHaveAttribute("aria-selected", "true");

    const [sample] = within(steps).getAllByRole("link", {
      name: /Website search: Sample Careers/,
    });
    await user.click(sample!);
    expect(tab("Step log")).toHaveAttribute("aria-selected", "true");
    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Website search: Sample Careers",
      }),
    ).toBeInTheDocument();
  });

  it("opens the graph when no agent has worked in the run yet", async () => {
    fakeSession(member);
    fakeActivityApi({
      detail: {
        ...LONG_RUN,
        steps: LONG_RUN.steps.map((step) => ({ ...step, kind: "system" })),
      },
    });
    renderApp(`/activity/runs/${LONG_RUN_ID}`);

    await screen.findByText("No agent has worked in this run yet.");
    expect(tab("Workflow graph")).toHaveAttribute("aria-selected", "true");
  });
});
