import { screen, within } from "@testing-library/react";
import { toast } from "sonner";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  FAILED_RUN,
  PARTIAL_RUN,
  PARTIAL_RUN_ID,
  fakeActivityApi,
} from "@/design-system/fixtures/activity";
import { http, HttpResponse } from "msw";

import { member, fakeSession } from "@/test/auth";
import { server } from "@/test/server";
import { FakeEventSource } from "@/test/fake-event-source";
import { renderApp } from "@/test/render";

import { workflowRunDetailSchema } from "../api/activity-api";
import { showRunEnd } from "../components/show-run-end";
import { FLOW_STATUS_WORDS } from "../helpers/activity";
import { runEndWords } from "../helpers/run-ends";

const SLOWED =
  "LinkedIn asked the app to slow down, so its search stopped for this time. Postings saved before are kept.";

beforeEach(() => {
  vi.stubGlobal("EventSource", FakeEventSource);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  FakeEventSource.reset();
});

describe("a run done with a problem (agents A14)", () => {
  it("is read as its own status, never as an unknown one", () => {
    const read = workflowRunDetailSchema.parse({
      ...PARTIAL_RUN,
      steps: PARTIAL_RUN.steps.map((step) => ({ ...step, reason: undefined })),
    });
    expect(read.status).toBe("partial");
    expect(read.steps.map((step) => step.status)).toEqual([
      "success",
      "partial",
      "partial",
    ]);
    expect(read.steps.every((step) => step.reason == null)).toBe(true);
    expect(FLOW_STATUS_WORDS.partial).toBe("Done with a problem");
  });

  it("toasts as a warning with its reason and its new postings", () => {
    const warning = vi.spyOn(toast, "warning");
    const error = vi.spyOn(toast, "error");
    expect(runEndWords(PARTIAL_RUN)).toEqual({
      title: "Job search: Done with a problem",
      lines: [
        "Platform engineer in Lyon.",
        `www.linkedin.com: ${SLOWED}`,
        "47 new postings added.",
      ],
      postings: 47,
    });
    showRunEnd(PARTIAL_RUN);
    expect(warning).toHaveBeenCalledWith(
      "Job search: Done with a problem",
      expect.objectContaining({ id: `run-end:${PARTIAL_RUN_ID}` }),
    );
    expect(error).not.toHaveBeenCalled();
  });

  it("says why an application had nothing to do, and is no failure", () => {
    const closed = {
      ...FAILED_RUN,
      status: "skipped" as const,
      reason:
        "Application: The site says this posting is closed. Nothing was sent.",
    };
    const error = vi.spyOn(toast, "error");
    expect(runEndWords(closed).title).toBe("Application: Skipped");
    expect(runEndWords(closed).lines).toContain(closed.reason);
    showRunEnd(closed);
    expect(error).not.toHaveBeenCalled();
  });

  it("shows its word, its colour and why on the list and on its page", async () => {
    fakeSession(member);
    fakeActivityApi();
    renderApp("/activity");
    const row = (
      await screen.findByRole("region", { name: "Workflow runs" })
    ).querySelector(`[data-status="partial"]`);
    expect(row).not.toBeNull();
    expect(row?.querySelector("svg")).toHaveClass("text-warning");
    expect(row).toHaveTextContent("Done with a problem");
  });

  it("says why on the run's page, on the run and on each step", async () => {
    fakeSession(member);
    fakeActivityApi();
    renderApp(`/activity/runs/${PARTIAL_RUN_ID}`);
    expect(await screen.findByTestId("run-reason")).toHaveTextContent(
      `www.linkedin.com: ${SLOWED}`,
    );
    expect(screen.getAllByText("Done with a problem").length).toBeGreaterThan(
      0,
    );
    const steps = screen.getByRole("list", { name: "Steps of this run" });
    const reasons = within(steps)
      .getAllByTestId("step-reason")
      .map((one) => one.textContent);
    expect(reasons).toEqual(["3 of 4 postings saved.", SLOWED]);
    // The website's own note stays beside its reason; the reader's count is said once.
    expect(within(steps).getByText("47 found")).toBeInTheDocument();
    expect(within(steps).getAllByText(/3 of 4 postings saved/)).toHaveLength(1);
  });

  it("says why first, above the summary, with the posting to open", async () => {
    fakeSession(member);
    fakeActivityApi();
    const reason = "The answer writer stopped: the model key was refused.";
    server.use(
      http.get("*/api/activity/runs/:id", () =>
        HttpResponse.json({ ...FAILED_RUN, reason }),
      ),
    );
    renderApp(`/activity/runs/${FAILED_RUN.id}`);
    const why = await screen.findByRole("region", { name: "Why it failed" });
    expect(within(why).getByTestId("run-reason")).toHaveTextContent(reason);
    expect(
      within(why).getByRole("link", { name: "Open the posting" }),
    ).toHaveAttribute(
      "href",
      `/jobs/${encodeURIComponent(FAILED_RUN.subject?.job_id ?? "")}`,
    );
    // About is text while the reason card names the posting: one link to it on the page.
    const posting = `/jobs/${encodeURIComponent(FAILED_RUN.subject?.job_id ?? "")}`;
    expect(
      screen
        .getAllByRole("link")
        .filter((link) => link.getAttribute("href") === posting),
    ).toHaveLength(1);
    const summary = screen.getByText("Triggered by");
    expect(
      why.compareDocumentPosition(summary) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      screen.getAllByText(FLOW_STATUS_WORDS.failure).length,
    ).toBeGreaterThan(0);
  });
});
