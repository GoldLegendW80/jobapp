import { describe, expect, it } from "vitest";

import { queueItem } from "@/test/apply-queue";

import { serverOffset } from "../helpers/full-auto-state";
import {
  asksDocumentLook,
  canCancel,
  canReject,
  canSayNotSent,
  cancelAllOf,
  cancelAsk,
  cancelResultLine,
  OTHER_NOT_CANCELLED,
  checkLine,
  isWaiting,
  leftLine,
  needsPostingPage,
  QUEUE_POLL_MS,
  QUEUE_WAIT_POLL_MS,
  queuePoll,
  OTHER_REASON,
  reasonLine,
} from "../helpers/queue-state";

/** A separator dash: an em dash, an en dash, or a hyphen between spaces. */
const SEPARATOR = /[–—]| - /;

it("keeps an ended manual session waiting for explicit resolution on the posting page", () => {
  const item = queueItem(1, "queued", {
    mode: "manual",
    needs: "session_ended",
  });
  expect(isWaiting(item)).toBe(true);
  expect(canCancel(item)).toBe(false);
  expect(canReject(item)).toBe(false);
  expect(needsPostingPage(item)).toBe(true);
});

describe("the line of a document and its check", () => {
  it.each([
    ["cv", 3, "one_page", 0, "CV version 3: fits on one page"],
    ["letter", 2, "overflow", 0, "Letter version 2: runs over one page"],
    ["cv", 1, null, 0, "CV version 1: page not checked yet"],
    ["cv", 1, "rendering", 0, "CV version 1: page not checked yet"],
    [
      "cv",
      4,
      "one_page",
      1,
      "CV version 4: fits on one page, 1 correction to look at",
    ],
    [
      "letter",
      5,
      "overflow",
      3,
      "Letter version 5: runs over one page, 3 corrections to look at",
    ],
    ["cv", null, "one_page", 0, "CV: fits on one page"],
    ["portfolio", 2, "one_page", 0, "Portfolio version 2: fits on one page"],
  ] as const)("%s %s %s %s", (kind, number, fit, corrections, line) => {
    expect(checkLine(kind, { number, fit, corrections })).toBe(line);
    expect(line).not.toMatch(SEPARATOR);
  });

  it("leaves the corrections out when nobody is asked to look", () => {
    const check = { number: 2, fit: "one_page", corrections: 2 };
    expect(checkLine("letter", check, false)).toBe(
      "Letter version 2: fits on one page",
    );
  });

  it.each([
    ["review", true],
    ["full_auto", false],
    ["direct", false],
  ])("asks a look at the documents of a %s item: %s", (mode, asks) => {
    expect(asksDocumentLook(queueItem(1, "ready", { mode }))).toBe(asks);
  });

  // A32: "Review these documents before approval." only where an approval can be given.
  it.each([
    ["ready", true],
    ["needs_person", false],
    ["held", false],
    ["submit_unknown", false],
    ["failed", false],
  ] as const)("asks the look of a Review first item %s: %s", (state, asks) => {
    expect(asksDocumentLook(queueItem(1, state, { mode: "review" }))).toBe(
      asks,
    );
  });
});

describe("what is left", () => {
  it.each([
    [0, 0, null],
    [1, 1, "1 field left for you, required."],
    [1, 0, "1 field left for you, optional."],
    [3, 0, "3 fields left for you, all optional."],
    [3, 1, "3 fields left for you, 1 of them required."],
    [3, 3, "3 fields left for you, 3 of them required."],
  ] as const)("%s left, %s required", (left, required, line) => {
    expect(
      leftLine(queueItem(1, "ready", { left, required_left: required })),
    ).toBe(line);
  });
});

describe("why an item came back", () => {
  it("shows the api's sentence first", () => {
    expect(reasonLine(null)).toBeNull();
    expect(reasonLine({ code: "stale", sentence: "The form changed." })).toBe(
      "The form changed.",
    );
  });

  it.each([
    ["signin", "The site asked you to sign in, so it waits for you."],
    ["captcha", "The site asked for a captcha, so it waits for you."],
    ["other", "Another reason: open it to see where it stopped."],
    [
      "form_changed",
      "The form changed since it was filled, so it waits for you.",
    ],
    [
      "email_code",
      "The site sent a code by e-mail that only you can read, so it waits for you.",
    ],
    ["needs_person", "The form needed you before it could go on."],
  ])("labels %s, a code the api sends without a sentence", (code, label) => {
    expect(reasonLine({ code, sentence: null })).toBe(label);
    expect(reasonLine({ code, sentence: "" })).toBe(label);
  });

  it.each([
    "browser_gone",
    "Signin",
    "sign_in",
    "constructor",
    "toString",
    "__proto__",
    "hasOwnProperty",
    "",
  ])("says an unknown code %j in words, never raw", (code) => {
    expect(reasonLine({ code, sentence: null })).toBe(OTHER_REASON);
  });

  it("gives every label as a sentence without a separator dash or a raw code", () => {
    const codes = [
      "captcha",
      "signin",
      "email_code",
      "required_left",
      "payment_requested",
      "no_adapter",
      "needs_person",
      "form_changed",
      "no_documents",
      "no_capability",
      "put_file_failed",
      "failed",
      "ended",
      "host_not_allowed",
      "unreadable",
      "other",
    ];
    const labels = codes.map((code) => reasonLine({ code, sentence: null }));
    expect(new Set(labels).size).toBe(codes.length);
    for (const label of labels) {
      expect(label).toMatch(/^[A-Z].*\.$/);
      expect(label).not.toMatch(SEPARATOR);
      expect(label).not.toMatch(/_/);
      expect(label).not.toBe(OTHER_REASON);
    }
  });
});

describe("the actions of each state", () => {
  // A24 (owner, 2026-11-26): Cancel at any moment before an end; "It was not sent" after a
  // send the app could not confirm.
  it.each([
    ["ready", true, true, true, false, false],
    ["needs_person", true, true, true, false, true],
    ["refused_by_site", true, false, true, false, true],
    ["submit_unknown", true, false, false, true, true],
    ["queued", false, false, true, false, false],
    ["filling", false, false, true, false, false],
    ["approved", false, false, true, false, false],
    ["held", false, false, true, false, false],
    ["submitting", false, false, true, false, false],
    ["submitted", false, false, false, false, false],
    ["cancelled", false, false, false, false, false],
    ["a_state_from_later", false, false, false, false, false],
  ] as const)("%s", (state, waiting, reject, cancel, notSent, page) => {
    const item = queueItem(1, state);
    expect(isWaiting(item)).toBe(waiting);
    expect(canReject(item)).toBe(reject);
    expect(canCancel(item)).toBe(cancel);
    expect(canSayNotSent(item)).toBe(notSent);
    expect(needsPostingPage(item)).toBe(page);
  });

  it.each(["full_auto", "direct", "review"])(
    "offers Cancel in every state under way in mode %s, and never in Apply myself",
    (mode) => {
      for (const state of ["queued", "filling", "approved", "submitting"]) {
        expect(canCancel(queueItem(1, state, { mode }))).toBe(true);
        expect(canCancel(queueItem(1, state, { mode: "manual" }))).toBe(false);
      }
    },
  );

  it("leaves a held item's Cancel to its countdown", () => {
    const held = queueItem(1, "held", { hold_until: "2026-10-14T09:15:00Z" });
    expect(canCancel(held)).toBe(false);
    expect(cancelAllOf([held])).toEqual([held]);
  });

  it("keeps an e-mail application being sent to the mail's own end", () => {
    for (const state of ["submitting", "submit_unknown"]) {
      const item = queueItem(1, state, { ats: "email" });
      expect(canCancel(item)).toBe(false);
      expect(canSayNotSent(item)).toBe(false);
    }
  });

  it("asks whether it may have been sent once a send button was clicked", () => {
    expect(cancelAsk(queueItem(1, "filling")).sentence).toBe(
      "Nothing is sent, and it leaves the queue.",
    );
    const sending = cancelAsk(queueItem(1, "submitting"));
    expect(sending.sentence).toMatch(/send button was already clicked/);
    expect(sending.sentence).not.toMatch(SEPARATOR);
  });
});

describe("Cancel all", () => {
  it("names every item under way that its own Cancel stops", () => {
    const items = [
      queueItem(1, "queued"),
      queueItem(2, "submitting"),
      queueItem(3, "ready"),
      queueItem(4, "submit_unknown"),
      queueItem(5, "filling", { mode: "manual" }),
    ];
    expect(cancelAllOf(items).map((item) => item.title)).toEqual([
      "Robotics Engineer 1",
      "Robotics Engineer 2",
      "Robotics Engineer 3",
    ]);
  });

  it.each([
    [
      { stopped: true, state: "cancelled", detail: null },
      "Example Robotics, Robotics Engineer 1: cancelled, nothing was sent.",
    ],
    [
      { stopped: true, state: "submit_unknown", detail: null },
      "Example Robotics, Robotics Engineer 1: stopped, but it may have been sent. Check the site or your mail.",
    ],
    [
      { stopped: false, state: null, detail: "It already ended." },
      "Example Robotics, Robotics Engineer 1: not cancelled. It already ended.",
    ],
    [
      { stopped: false, state: null, detail: null },
      `Example Robotics, Robotics Engineer 1: not cancelled. ${OTHER_NOT_CANCELLED}`,
    ],
  ])("says what each result is: %o", (result, line) => {
    const said = cancelResultLine(queueItem(1, "queued"), {
      application_id: "a",
      code: null,
      ...result,
    });
    expect(said).toBe(line);
    expect(said).not.toMatch(SEPARATOR);
  });
});

describe("how often the queue is read again", () => {
  const now = Date.parse("2026-10-14T09:00:00Z");

  it("polls only while something is under way", () => {
    expect(queuePoll(undefined, now)).toBe(false);
    expect(queuePoll({ items: [], waiting_on_you: 0 }, now)).toBe(false);
    expect(
      queuePoll(
        {
          items: [queueItem(1, "ready"), queueItem(2, "needs_person")],
          waiting_on_you: 2,
        },
        now,
      ),
    ).toBe(false);
    expect(
      queuePoll(
        {
          items: [queueItem(1, "ready"), queueItem(2, "submitting")],
          waiting_on_you: 1,
        },
        now,
      ),
    ).toBe(QUEUE_POLL_MS);
  });

  it("refreshes at the earliest hold expiry on the server's clock", () => {
    const queue = {
      now: "2001-02-03T10:00:00Z",
      items: [
        queueItem(1, "held", { hold_until: "2001-02-03T10:10:00Z" }),
        queueItem(2, "held", { hold_until: "2001-02-03T10:05:00Z" }),
        queueItem(3, "ready"),
      ],
      waiting_on_you: 1,
    };
    const offset = serverOffset(queue.now, now);

    expect(queuePoll(queue, now, offset)).toBe(300_000);
    expect(queuePoll(queue, now + 299_000, offset)).toBe(1_000);
    expect(queuePoll(queue, now + 300_000, offset)).toBe(QUEUE_POLL_MS);
    expect(queuePoll(queue, now + 301_000, offset)).toBe(QUEUE_POLL_MS);
  });

  it.each([undefined, null, "not a date"])(
    "keeps checking a hold with no usable expiry (%s) at a slower rate",
    (hold_until) => {
      expect(
        queuePoll(
          {
            items: [queueItem(1, "held", { hold_until })],
            waiting_on_you: 0,
          },
          now,
        ),
      ).toBe(QUEUE_WAIT_POLL_MS);
    },
  );

  it("keeps checking paced approvals at a slower rate because the api exposes no expiry", () => {
    expect(
      queuePoll(
        {
          items: [queueItem(1, "approved", { needs: "host_pace" })],
          waiting_on_you: 0,
        },
        now,
      ),
    ).toBe(QUEUE_WAIT_POLL_MS);
  });

  it.each([
    ["2001-02-03T09:59:59Z", QUEUE_WAIT_POLL_MS],
    ["2001-02-03T10:00:00Z", QUEUE_WAIT_POLL_MS],
    ["2001-02-03T10:00:01Z", 1_000],
    ["2001-02-03T10:01:00Z", 60_000],
    [undefined, QUEUE_WAIT_POLL_MS],
    [null, QUEUE_WAIT_POLL_MS],
    ["not a date", QUEUE_WAIT_POLL_MS],
  ] as const)(
    "follows a paced Full auto hold on the server's clock, then the pace fallback (%s)",
    (hold_until, interval) => {
      const queue = {
        now: "2001-02-03T10:00:00Z",
        items: [
          queueItem(1, "held", {
            mode: "full_auto",
            needs: "host_pace",
            hold_until,
          }),
        ],
        waiting_on_you: 0,
      };

      expect(queuePoll(queue, now, serverOffset(queue.now, now))).toBe(
        interval,
      );
    },
  );

  it.each(["queued", "filling", "ready", "approved", "submitting"])(
    "keeps the active work interval for %s beside a paced Full auto item past its hold",
    (state) => {
      const queue = {
        now: "2001-02-03T10:00:00Z",
        items: [
          queueItem(1, "held", {
            mode: "full_auto",
            needs: "host_pace",
            hold_until: "2001-02-03T09:59:59Z",
          }),
          queueItem(2, state, { mode: "full_auto" }),
        ],
        waiting_on_you: 0,
      };

      expect(queuePoll(queue, now, serverOffset(queue.now, now))).toBe(
        QUEUE_POLL_MS,
      );
    },
  );

  it.each([
    ["2026-10-14T09:01:00Z", QUEUE_POLL_MS],
    ["2026-10-14T09:00:01Z", 1_000],
  ] as const)(
    "uses the earliest refresh when active work and a hold coexist",
    (hold_until, interval) => {
      expect(
        queuePoll(
          {
            items: [
              queueItem(1, "held", { hold_until }),
              queueItem(2, "submitting"),
            ],
            waiting_on_you: 0,
          },
          now,
        ),
      ).toBe(interval);
    },
  );

  it.each([
    ["2026-10-14T09:01:00Z", QUEUE_WAIT_POLL_MS],
    ["2026-10-14T09:00:01Z", 1_000],
  ] as const)(
    "uses the earlier of a hold expiry and the pace fallback",
    (hold_until, interval) => {
      expect(
        queuePoll(
          {
            items: [
              queueItem(1, "held", { hold_until }),
              queueItem(2, "approved", { needs: "host_pace" }),
            ],
            waiting_on_you: 0,
          },
          now,
        ),
      ).toBe(interval);
    },
  );
});
