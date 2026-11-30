import { describe, expect, it } from "vitest";

import { fakeApplication } from "@/test/apply";
import { queueItem } from "@/test/apply-queue";

import { endedAt, endedOf, endOf, stageOf } from "../helpers/queue-groups";

/** A separator dash: an em dash, an en dash, or a hyphen between spaces. */
const SEPARATOR = /[–—]| - /;

describe("the stage pill of a queue card", () => {
  it.each([
    [queueItem(1, "ready"), "Ready to approve", "warning"],
    [
      queueItem(1, "ready", { review_agent: true }),
      "Ready to confirm",
      "warning",
    ],
    [queueItem(1, "ready", { mode: "full_auto" }), "Checking", "info"],
    [queueItem(1, "ready", { mode: "direct" }), "Checking", "info"],
    [queueItem(1, "needs_person", { needs: "signin" }), "Needs you", "warning"],
    [
      queueItem(1, "needs_person", { needs: "agent_waits" }),
      "Needs your answer",
      "warning",
    ],
    [
      queueItem(1, "needs_person", { needs: "agent_asked" }),
      "Needs your answer",
      "warning",
    ],
    [
      queueItem(1, "submitting", { needs: "agent_waits" }),
      "Needs your answer",
      "warning",
    ],
    [
      queueItem(1, "rehearsed", { mode: "full_auto", rehearsal: true }),
      "Needs your answer",
      "warning",
    ],
    [queueItem(1, "submit_unknown"), "May have been sent", "warning"],
    [queueItem(1, "refused_by_site"), "Refused by the site", "danger"],
    [
      queueItem(1, "queued", { needs: "browser_line", place: 1 }),
      "Next in line",
      "accent",
    ],
    [
      queueItem(1, "queued", { needs: "browser_line", place: 3 }),
      "Place 3 in line",
      "info",
    ],
    [
      queueItem(1, "queued", { needs: "browser_line", place: null }),
      "In line",
      "info",
    ],
    [
      queueItem(1, "queued", { needs: "documents:writing" }),
      "Writing documents",
      "info",
    ],
    [queueItem(1, "queued"), "Starting", "info"],
    [
      queueItem(1, "queued", { mode: "manual", needs: "session_ended" }),
      "Needs you",
      "warning",
    ],
    [queueItem(1, "filling"), "Filling the form", "info"],
    [queueItem(1, "filling", { mode: "manual" }), "In your browser", "info"],
    [queueItem(1, "approved"), "Sending", "info"],
    [queueItem(1, "held"), "Sending", "info"],
    [queueItem(1, "submitting"), "Sending", "info"],
    [queueItem(1, "a_state_from_a_newer_api"), "Under way", "info"],
  ])("%#: says %s", (item, text, tone) => {
    expect(stageOf(item)).toEqual({ text, tone });
    expect(text).not.toMatch(SEPARATOR);
  });
});

describe("the applications that ended", () => {
  const app = (id: string, state: string, extra = {}) =>
    fakeApplication(state, { id, ...extra });

  it("keeps the ends only, newest first as read, less what the queue still lists", () => {
    const recent = [
      app("a", "submitted"),
      app("b", "filling"),
      app("c", "cancelled"),
      app("d", "submit_unknown"),
      app("e", "rehearsed"),
      app("f", "rehearsed"),
      app("g", "posting_closed"),
      app("h", "failed"),
      app("i", "blocked"),
      app("j", "refused_by_site"),
    ];
    // A rehearsal still waiting for its answer is in the queue.
    expect(endedOf(recent, [{ id: "e" }]).map((one) => one.id)).toEqual([
      "a",
      "c",
      "f",
      "g",
      "h",
      "i",
    ]);
  });

  it("names each end, and none for an application not ended", () => {
    expect(endOf(app("a", "submitted"))).toEqual({
      text: "Sent",
      tone: "success",
    });
    expect(endOf(app("a", "cancelled"))?.text).toBe("Cancelled");
    expect(endOf(app("a", "posting_closed"))?.text).toBe("Posting closed");
    expect(endOf(app("a", "failed"))).toEqual({
      text: "Failed",
      tone: "danger",
    });
    expect(endOf(app("a", "blocked"))?.text).toBe("Not sent");
    expect(endOf(app("a", "submit_unknown"))).toBeNull();
    expect(endOf(app("a", "queued"))).toBeNull();
    expect(endOf(app("a", "toString"))).toBeNull();
  });

  it("dates a sent one by its send, any other by its last change", () => {
    expect(
      endedAt(
        app("a", "submitted", {
          submitted_at: "2026-10-16T09:00:00Z",
          updated_at: "2026-10-16T09:05:00Z",
        }),
      ),
    ).toBe("2026-10-16T09:00:00Z");
    expect(
      endedAt(app("a", "cancelled", { updated_at: "2026-10-17T10:00:00Z" })),
    ).toBe("2026-10-17T10:00:00Z");
  });
});
