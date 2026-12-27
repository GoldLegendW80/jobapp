import {
  createEvent,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { toast } from "sonner";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { fakeSession, member } from "@/test/auth";
import { fakeJobsApi, makeJob } from "@/test/jobs";
import { NOTICES } from "@/design-system/fixtures/posting-notices";
import { fakeProfile } from "@/test/profile";
import { renderApp } from "@/test/render";
import { server } from "@/test/server";

import {
  LIKED,
  MODE_HEADLINES,
  MODE_SENTENCES,
  SWIPE_TEXT,
  WHY_IT_FITS,
} from "../helpers/deck/card-text";
import { fakeDeck, makeCard, refused } from "@/test/deck";
import { FLICK_MIN_DISTANCE, SWIPE_THRESHOLD } from "../helpers/deck/gesture";

const NEVER =
  "This role matches one of your roles to never apply for, so it is never applied to.";
const SAME_ROLE =
  "An application to the same role at this company is already under way.";
const ALREADY = "You already applied to this posting.";

const card = () => screen.findByTestId("deck-card");
const title = async () =>
  within(await card()).getByRole("heading", { level: 2 }).textContent;
/** Waits until the card on top is the one named. */
const onTop = (name: string) =>
  waitFor(async () => {
    expect(await title()).toBe(name);
  });
/** A toast (an earlier test's may still be leaving). */
const toastSays = async (text: string) => {
  expect((await screen.findAllByText(text))[0]).toBeVisible();
};
const likeButton = () => screen.getByRole("button", { name: "Like" });
const passButton = () => screen.getByRole("button", { name: "Pass" });
const undoButton = () => screen.getByRole("button", { name: /Undo last/ });

/** A person with postings and skills: an empty deck then means "under the threshold". */
function withPostingsAndSkills() {
  fakeJobsApi([makeJob(1)]);
  fakeProfile();
}

async function open(
  cards = [makeCard(1), makeCard(2), makeCard(3)],
  options = {},
) {
  withPostingsAndSkills();
  const deck = fakeDeck(cards, options);
  const app = renderApp("/discover");
  await card();
  return { deck, app };
}

/** A precise pointer (a mouse) or a touch screen, as the media query `(pointer: fine)` says. */
function finePointer(on: boolean) {
  vi.spyOn(window, "matchMedia").mockImplementation(
    (query: string) =>
      ({
        matches: on && query === "(pointer: fine)",
        media: query,
        onchange: null,
        addListener: () => {},
        removeListener: () => {},
        addEventListener: () => {},
        removeEventListener: () => {},
        dispatchEvent: () => false,
      }) as MediaQueryList,
  );
}

function reducedMotion(on: boolean) {
  vi.spyOn(window, "matchMedia").mockImplementation(
    (query: string) =>
      ({
        matches: on && query.includes("reduce"),
        media: query,
        onchange: null,
        addListener: () => {},
        removeListener: () => {},
        addEventListener: () => {},
        removeEventListener: () => {},
        dispatchEvent: () => false,
      }) as MediaQueryList,
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
  toast.dismiss();
  window.localStorage.clear();
  fakeSession(member);
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
});

describe("the card", () => {
  it("shows the spec's fields in plain words", async () => {
    await open([
      makeCard(1, {
        contract_type: "Freelance",
        pay: "600 EUR a day",
        work_mode: "remote",
        location: "",
      }),
    ]);
    const shown = await card();
    expect(
      within(shown).getByRole("heading", { name: "Example Role 1" }),
    ).toBeVisible();
    expect(shown).toHaveTextContent("Example Robotics 1");
    expect(shown).toHaveTextContent("Remote");
    expect(shown).toHaveTextContent("Freelance mission");
    expect(shown).toHaveTextContent("600 EUR a day");
    expect(shown).toHaveTextContent(
      "Matches: Python, FastAPI. Gap: Kubernetes.",
    );
    expect(
      within(shown).getByRole("link", { name: /via Greenhouse/ }),
    ).toHaveAttribute("href", "https://boards.example.org/example/jobs/1");
    expect(within(shown).getByLabelText("Fit 89 out of 100")).toBeVisible();
    expect(screen.getByText("1 posting left")).toBeVisible();
    expect(
      screen.getByRole("article", {
        name: "Example Role 1 at Example Robotics 1, Remote, Freelance mission, 600 EUR a day, Fit 89",
      }),
    ).toHaveAccessibleDescription("Matches: Python, FastAPI. Gap: Kubernetes.");
    expect(passButton()).toHaveAttribute("aria-keyshortcuts", "ArrowLeft");
    expect(likeButton()).toHaveAttribute("aria-keyshortcuts", "ArrowRight");
  });

  it.each([
    ["review", "Like: Review first"],
    ["full_auto", "Like: Full auto"],
  ] as const)(
    "names the mode a Like runs in (%s) and links it to the Applications settings",
    async (mode, said) => {
      await open(undefined, { mode });
      const badge = screen.getByTestId("deck-mode");
      expect(badge).toHaveTextContent(new RegExp(`^${said}$`));
      expect(badge).toHaveAttribute("href", "/settings/applications");
      // Right under Like, what a Like does in that mode, and the way to change it.
      const words = screen.getByRole("region", { name: "After a Like" });
      expect(words).toHaveTextContent(MODE_HEADLINES[mode]);
      expect(words).toHaveTextContent(MODE_SENTENCES[mode]);
      expect(
        within(words).getByRole("link", { name: "Change the mode" }),
      ).toHaveAttribute("href", "/settings/applications");
      expect(
        screen.getByTestId("deck-controls").compareDocumentPosition(words) &
          Node.DOCUMENT_POSITION_FOLLOWING,
      ).toBeTruthy();
    },
  );

  it("says in Full auto that a Like applies, with no step between the Like and the application", async () => {
    const { deck } = await open(undefined, { mode: "full_auto" });
    expect(
      screen.getByRole("region", { name: "After a Like" }),
    ).toHaveTextContent(/^After a LikeA Like applies/);
    await userEvent.click(likeButton());
    await onTop("Example Role 2");
    expect(deck.calls).toContain(`POST like ${makeCard(1).id}`);
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });

  it("says Pay not given, muted, when the posting states no pay", async () => {
    await open([makeCard(1, { pay: null })]);
    const shown = await card();
    expect(within(shown).getByText("Pay not given")).toHaveClass(
      "text-muted-foreground",
    );
    expect(shown).toHaveAccessibleName(
      "Example Role 1 at Example Robotics 1, Lyon, France, Permanent, Pay not given, Fit 89",
    );
  });

  it("names Pass and Like under their round buttons, and a tap on the name acts too", async () => {
    const { deck } = await open();
    const controls = screen.getByTestId("deck-controls");
    for (const name of ["Pass", "Like"]) {
      const label = within(controls).getByText(name, { selector: "label" });
      expect(label).toBeVisible();
      expect(label).toHaveAttribute(
        "for",
        screen.getByRole("button", { name }).id,
      );
    }
    await userEvent.click(
      within(controls).getByText("Like", { selector: "label" }),
    );
    await onTop("Example Role 2");
    expect(deck.calls).toContain(`POST like ${makeCard(1).id}`);
  });

  it("offers the keys only to a precise pointer", async () => {
    finePointer(true);
    const first = await open();
    expect(screen.getByTestId("deck-keys")).toHaveTextContent(
      "Keys: left arrow to pass, right arrow to like, U to undo the last one.",
    );
    first.app.unmount();
    finePointer(false);
    await open();
    expect(screen.queryByTestId("deck-keys")).toBeNull();
    expect(passButton()).toBeVisible();
  });

  it("opens the posting's text under More", async () => {
    await open(undefined, {
      postings: {
        [makeCard(1).id]: { posting_text: "We build example robots." },
      },
    });
    await userEvent.click(
      within(await card()).getByRole("button", { name: "More" }),
    );
    expect(await screen.findByTestId("deck-posting-text")).toHaveTextContent(
      "We build example robots.",
    );
  });

  it("reads the posting's headings and lists under More, as on its page", async () => {
    await open(undefined, {
      postings: {
        [makeCard(1).id]: {
          posting_text:
            "Requirements:\n- Five years of Python\n- Some C++\n\nWe build example robots.",
        },
      },
    });
    await userEvent.click(
      within(await card()).getByRole("button", { name: "More" }),
    );
    const text = await screen.findByTestId("deck-posting-text");
    expect(
      within(text).getByRole("heading", { name: "Requirements:" }),
    ).toBeVisible();
    expect(
      within(within(text).getByRole("list")).getAllByRole("listitem"),
    ).toHaveLength(2);
    expect(within(text).getByText("We build example robots.").tagName).toBe(
      "SPAN",
    );
  });
});

describe("why it fits", () => {
  const why = () => screen.findByRole("region", { name: WHY_IT_FITS.title });

  it("shows the fit, the blend, career and culture with their bands, and the reading's points", async () => {
    await open(undefined, {
      postings: {
        [makeCard(1).id]: {
          match_career: 74,
          match_culture: 88,
          blend: 83,
          match: {
            career: 74,
            culture: 88,
            strengths: ["Owns pipelines end to end", "Two", "Three", "Four"],
            gaps: ["No Scala yet"],
            rated_at: "2026-11-28T08:00:00Z",
            current: true,
          },
        },
      },
    });
    const panel = await why();
    const bars = await within(panel).findAllByRole("progressbar");
    // The blend first, then the keyword fit.
    expect(bars.map((bar) => bar.getAttribute("aria-valuetext"))).toEqual([
      "83",
      "89",
      "74",
      "88",
    ]);
    for (const name of ["Blend", "Keyword fit", "Career", "Culture"])
      expect(within(panel).getByRole("progressbar", { name })).toBeVisible();
    expect(panel).toHaveTextContent("Good");
    expect(panel).toHaveTextContent("Strong");
    const strengths = within(panel).getByRole("list", { name: "Strengths" });
    expect(within(strengths).getAllByRole("listitem")).toHaveLength(3);
    expect(
      within(panel).getByRole("list", { name: "Gaps in the match" }),
    ).toHaveTextContent("No Scala yet");
    expect(panel).not.toHaveTextContent(WHY_IT_FITS.changed);
    expect(panel).toHaveTextContent(
      "Matches: Python, FastAPI. Gap: Kubernetes.",
    );
  });

  it("follows the card and its Pass and Like in the page, as it shows stacked", async () => {
    await open();
    const panel = await why();
    const before = (a: Element, b: Element) =>
      Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
    for (const name of ["Pass", "Like"])
      expect(before(screen.getByRole("button", { name }), panel)).toBe(true);
    expect(before(screen.getByTestId("deck-controls"), panel)).toBe(true);
  });

  it("says when the assistant has not read the posting yet, with the fit alone", async () => {
    await open();
    const panel = await why();
    expect(await within(panel).findByText(WHY_IT_FITS.notRead)).toBeVisible();
    expect(within(panel).getAllByRole("progressbar")).toHaveLength(1);
  });

  it("says what to know before applying in full, visa and language included", async () => {
    await open([makeCard(1, { notices: NOTICES })]);
    const panel = await why();
    const list = within(panel).getByRole("list", { name: "Before you apply" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(NOTICES.length);
    expect(list).toHaveTextContent(NOTICES[0]!.text);
  });

  it("says a reading that could not be loaded, and Retry reads it again", async () => {
    withPostingsAndSkills();
    fakeDeck([makeCard(1)]);
    let fail = true;
    server.use(
      http.get("*/api/jobs/:id", () =>
        fail
          ? HttpResponse.json({ detail: "Server error" }, { status: 500 })
          : undefined,
      ),
    );
    renderApp("/discover");
    const panel = await why();
    expect(await within(panel).findByText(WHY_IT_FITS.failed)).toBeVisible();
    fail = false;
    await userEvent.click(within(panel).getByRole("button", { name: "Retry" }));
    expect(await within(panel).findByText(WHY_IT_FITS.notRead)).toBeVisible();
  });

  it("reads one posting per card on top, no more", async () => {
    const reads: string[] = [];
    // A listener, not a handler: the deck's own handlers answer first.
    server.events.on("request:start", ({ request }) => {
      const { pathname } = new URL(request.url);
      if (request.method === "GET" && /\/api\/jobs\/0{8}-/.test(pathname))
        reads.push(pathname.split("/").pop()!);
    });
    await open();
    await why();
    await waitFor(() => {
      expect(reads).toEqual([makeCard(1).id]);
    });
    await userEvent.click(passButton());
    await onTop("Example Role 2");
    await waitFor(() => {
      expect(reads).toEqual([makeCard(1).id, makeCard(2).id]);
    });
    server.events.removeAllListeners();
  });

  it("follows the card on top after a swipe", async () => {
    await open(undefined, {
      postings: {
        [makeCard(2).id]: { match_career: 61, match_culture: 42, blend: 70 },
      },
    });
    await userEvent.click(passButton());
    await onTop("Example Role 2");
    const panel = await why();
    expect(
      await within(panel).findByRole("progressbar", { name: "Career" }),
    ).toHaveAttribute("aria-valuetext", "61");
  });
});

describe("a Like", () => {
  it.each([
    ["review", LIKED.review],
    ["full_auto", LIKED.full_auto],
  ] as const)(
    "in %s takes the card away with the mode's toast",
    async (mode, said) => {
      const { deck } = await open(undefined, { mode });
      await userEvent.click(likeButton());
      await toastSays(said);
      await onTop("Example Role 2");
      expect(deck.calls).toContain(`POST like ${makeCard(1).id}`);
    },
  );

  it.each([
    ["never_apply", NEVER],
    ["same_role_live", SAME_ROLE],
    ["already_applied", ALREADY],
  ])(
    "refused as %s keeps the card, says why and offers Pass",
    async (code, detail) => {
      const { deck } = await open();
      deck.likeAnswers.set(makeCard(1).id, refused(code, detail));
      await userEvent.click(likeButton());
      expect(
        await screen.findByText(new RegExp(detail.slice(0, 30))),
      ).toBeVisible();
      expect(screen.getByRole("alert")).toHaveTextContent(
        SWIPE_TEXT.passOffered,
      );
      await onTop("Example Role 1");
      expect(likeButton()).toBeDisabled();
      expect(passButton()).toBeEnabled();
      await userEvent.click(passButton());
      await onTop("Example Role 2");
      expect(deck.calls.filter((c) => c.startsWith("POST like"))).toHaveLength(
        1,
      );
    },
  );

  it("answered 404 takes the card away", async () => {
    const { deck } = await open();
    deck.likeAnswers.set(makeCard(1).id, {
      status: 404,
      body: { detail: "Posting not found." },
    });
    await userEvent.click(likeButton());
    await toastSays(SWIPE_TEXT.gone);
    await onTop("Example Role 2");
  });

  it("is undone through apply's cancel and the card comes back", async () => {
    const { deck } = await open();
    await userEvent.click(likeButton());
    await onTop("Example Role 2");
    await userEvent.click(undoButton());
    await onTop("Example Role 1");
    expect(deck.calls).toContain(
      "POST cancel 00000000-0000-4000-9000-0000000000a1",
    );
  });

  it("reaching a send button before the cancel is too late to undo, and says it stopped it", async () => {
    const { deck } = await open();
    deck.applicationState = "filling";
    deck.cancelState = "submit_unknown";
    await userEvent.click(likeButton());
    await onTop("Example Role 2");
    await userEvent.click(undoButton());
    await toastSays(
      "Stopped, but too late to undo: it may already have been sent. Check the site or your mail.",
    );
    expect(deck.calls).toContain(
      "POST cancel 00000000-0000-4000-9000-0000000000a1",
    );
    await onTop("Example Role 2");
    expect(undoButton()).toBeDisabled();
  });

  it.each(["submitting", "submitted", "submit_unknown"])(
    "already %s is too late to undo and sends no cancel",
    async (state) => {
      const { deck } = await open();
      deck.applicationState = state;
      await userEvent.click(likeButton());
      await onTop("Example Role 2");
      await userEvent.click(undoButton());
      await toastSays(SWIPE_TEXT.tooLate);
      expect(deck.calls.some((c) => c.startsWith("POST cancel"))).toBe(false);
      await onTop("Example Role 2");
      expect(undoButton()).toBeDisabled();
    },
  );
});

describe("a Pass", () => {
  it("takes the card away and Undo last puts it back", async () => {
    const { deck } = await open();
    await userEvent.click(passButton());
    await toastSays(SWIPE_TEXT.passed);
    await onTop("Example Role 2");
    expect(undoButton()).toBeEnabled();
    await userEvent.click(undoButton());
    await onTop("Example Role 1");
    expect(deck.calls).toContain(`DELETE pass ${makeCard(1).id}`);
    expect(undoButton()).toBeDisabled();
  });

  it("refused (changed) keeps the card with the api's sentence", async () => {
    const { deck } = await open();
    deck.passAnswers.set(
      makeCard(1).id,
      refused("in_progress", "An application of this posting is under way."),
    );
    await userEvent.click(passButton());
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "An application of this posting is under way.",
    );
    await onTop("Example Role 1");
  });

  it("of the last card leaves only its undo: no Like is ever sent for a passed card", async () => {
    finePointer(true);
    const { deck } = await open([makeCard(1)]);
    await userEvent.click(passButton());
    expect(
      await screen.findByText("Nothing new above your threshold of 70."),
    ).toBeVisible();
    expect(screen.queryByRole("button", { name: "Like" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Pass" })).toBeNull();
    expect(undoButton()).toBeEnabled();
    expect(screen.queryByTestId("deck-keys")).toBeNull();
    await userEvent.keyboard("{ArrowRight}");
    expect(deck.calls.some((c) => c.startsWith("POST like"))).toBe(false);
    await userEvent.click(undoButton());
    await onTop("Example Role 1");
    await userEvent.click(likeButton());
    await toastSays(LIKED.review);
    const id = makeCard(1).id;
    const order = deck.calls.filter((c) => c.includes(id));
    expect(order).toEqual([
      `POST pass ${id}`,
      `DELETE pass ${id}`,
      `POST like ${id}`,
    ]);
  });
});

describe("one card in flight", () => {
  it("ignores a second swipe until the first is answered", async () => {
    const { deck } = await open();
    let release = () => {};
    deck.likeGate = new Promise<void>((resolve) => {
      release = resolve;
    });
    await userEvent.click(likeButton());
    expect(likeButton()).toBeDisabled();
    expect(passButton()).toBeDisabled();
    await userEvent.keyboard("{ArrowRight}{ArrowLeft}");
    expect(deck.calls.filter((c) => c.startsWith("POST"))).toHaveLength(1);
    release();
    await onTop("Example Role 2");
    expect(deck.calls.filter((c) => c.startsWith("POST"))).toEqual([
      `POST like ${makeCard(1).id}`,
    ]);
  });
});

describe("keyboard", () => {
  it("left passes, right likes, U undoes", async () => {
    const { deck } = await open();
    await userEvent.keyboard("{ArrowLeft}");
    await onTop("Example Role 2");
    await userEvent.keyboard("u");
    await onTop("Example Role 1");
    await userEvent.keyboard("{ArrowRight}");
    await onTop("Example Role 2");
    const id = makeCard(1).id;
    expect(
      deck.calls.filter((c) => c.startsWith("POST") || c.startsWith("DELETE")),
    ).toEqual([`POST pass ${id}`, `DELETE pass ${id}`, `POST like ${id}`]);
  });

  it("moves the focus to the new card's title and announces it", async () => {
    await open();
    const announce = screen.getByTestId("deck-announce");
    expect(announce).toHaveAttribute("aria-live", "polite");
    expect(announce).toHaveTextContent("");
    // Nothing takes the focus before a swipe.
    expect(document.activeElement).toBe(document.body);
    await userEvent.keyboard("{ArrowLeft}");
    await onTop("Example Role 2");
    const heading = within(await card()).getByRole("heading", { level: 2 });
    await waitFor(() => {
      expect(heading).toHaveFocus();
    });
    expect(announce).toHaveTextContent(
      "Passed Example Role 1. Now showing Example Role 2 at Example Robotics 2.",
    );
  });

  it("does nothing while the focus is in a filter field", async () => {
    const { deck } = await open();
    await userEvent.click(screen.getByRole("button", { name: "Advanced" }));
    screen.getByLabelText("Source").focus();
    fireEvent.keyDown(screen.getByLabelText("Source"), { key: "ArrowRight" });
    expect(deck.calls.some((c) => c.startsWith("POST"))).toBe(false);
  });
});

type PointerKind = "pointerDown" | "pointerMove" | "pointerUp";

/** A pointer event on the card at `x`, stamped `t` milliseconds, as a browser sends it. */
function point(kind: PointerKind, x: number, t: number) {
  const target = screen.getByTestId("deck-card");
  const event = createEvent[kind](target, {
    pointerId: 1,
    button: 0,
    clientX: x,
    clientY: 300,
  });
  Object.defineProperty(event, "timeStamp", { value: t });
  fireEvent(target, event);
}

/** A slow drag of `to` pixels: pressed, moved over 300 ms, held still, released. */
function drag(to: number) {
  point("pointerDown", 200, 1000);
  point("pointerMove", 200 + to / 2, 1150);
  point("pointerMove", 200 + to, 1300);
  point("pointerUp", 200 + to, 1400);
}

describe("drag", () => {
  it("past the threshold to the right is a Like, to the left a Pass", async () => {
    const { deck } = await open();
    drag(SWIPE_THRESHOLD + 10);
    await onTop("Example Role 2");
    drag(-(SWIPE_THRESHOLD + 10));
    await onTop("Example Role 3");
    expect(deck.calls.filter((c) => c.startsWith("POST"))).toEqual([
      `POST like ${makeCard(1).id}`,
      `POST pass ${makeCard(2).id}`,
    ]);
  });

  it("under the threshold springs back and sends nothing", async () => {
    const { deck } = await open();
    drag(SWIPE_THRESHOLD - 10);
    expect(screen.getByTestId("deck-card")).toHaveAttribute("data-dx", "0");
    expect(deck.calls.some((c) => c.startsWith("POST"))).toBe(false);
  });

  it("a fast flick under the threshold is a swipe, a slow one is not", async () => {
    const { deck } = await open();
    point("pointerDown", 200, 1000);
    point("pointerMove", 220, 1020);
    point("pointerMove", 250, 1040);
    point("pointerUp", 200 + FLICK_MIN_DISTANCE + 28, 1050);
    await onTop("Example Role 2");
    expect(deck.calls).toContain(`POST like ${makeCard(1).id}`);
  });

  it("a flick too short to mean anything springs back", async () => {
    const { deck } = await open();
    point("pointerDown", 200, 1000);
    point("pointerMove", 190, 1010);
    point("pointerUp", 200 - (FLICK_MIN_DISTANCE - 10), 1030);
    expect(screen.getByTestId("deck-card")).toHaveAttribute("data-dx", "0");
    expect(deck.calls.some((c) => c.startsWith("POST"))).toBe(false);
  });

  it("past the threshold but thrown back toward the middle springs back", async () => {
    const { deck } = await open();
    point("pointerDown", 200, 1000);
    point("pointerMove", 350, 1300);
    point("pointerMove", 310, 1340);
    point("pointerUp", 200 + SWIPE_THRESHOLD + 4, 1350);
    expect(screen.getByTestId("deck-card")).toHaveAttribute("data-dx", "0");
    expect(deck.calls.some((c) => c.startsWith("POST"))).toBe(false);
  });

  it("shows the stamp of the side it goes, stronger with the distance", async () => {
    await open();
    const card = screen.getByTestId("deck-card");
    const stamp = (side: string) =>
      Number(
        card.querySelector<HTMLElement>(`[data-stamp="${side}"]`)?.style
          .opacity,
      );
    point("pointerDown", 200, 1000);
    point("pointerMove", 200 + SWIPE_THRESHOLD / 2, 1100);
    const half = stamp("like");
    expect(half).toBeGreaterThan(0);
    expect(half).toBeLessThan(1);
    expect(stamp("pass")).toBe(0);
    point("pointerMove", 200 + SWIPE_THRESHOLD, 1200);
    expect(stamp("like")).toBe(1);
    point("pointerMove", 200 - SWIPE_THRESHOLD, 1300);
    expect(stamp("like")).toBe(0);
    expect(stamp("pass")).toBe(1);
    expect(card.getAttribute("data-dx")).toBe(String(-SWIPE_THRESHOLD));
  });

  it("a tap on the card opens the whole posting", async () => {
    await open(undefined, {
      postings: {
        [makeCard(1).id]: { posting_text: "We build example robots." },
      },
    });
    point("pointerDown", 200, 1000);
    point("pointerUp", 202, 1080);
    expect(await screen.findByTestId("deck-posting-text")).toHaveTextContent(
      "We build example robots.",
    );
  });

  it("does not move the card with reduced motion: buttons only", async () => {
    reducedMotion(true);
    const { deck } = await open();
    drag(SWIPE_THRESHOLD + 50);
    expect(screen.getByTestId("deck-card")).toHaveAttribute("data-dx", "0");
    expect(screen.getByTestId("deck-card").style.transform).toBe("");
    expect(deck.calls.some((c) => c.startsWith("POST"))).toBe(false);
    await userEvent.click(likeButton());
    await onTop("Example Role 2");
  });

  it("draws the next cards behind the top one, out of reach, and only the top one with reduced motion", async () => {
    await open();
    const behind = screen.getAllByTestId("deck-card-behind");
    expect(behind).toHaveLength(2);
    for (const card of behind) {
      expect(card).toHaveAttribute("aria-hidden", "true");
      expect(card).toHaveAttribute("inert");
    }
    expect(screen.getAllByRole("article")).toHaveLength(1);
  });

  it("keeps a single card with reduced motion", async () => {
    reducedMotion(true);
    await open();
    expect(screen.queryAllByTestId("deck-card-behind")).toHaveLength(0);
  });
});

describe("the first visit", () => {
  it("shows how to swipe until the first swipe, then never again", async () => {
    const first = await open();
    expect(screen.getByTestId("deck-hint")).toHaveAttribute(
      "aria-hidden",
      "true",
    );
    await userEvent.click(passButton());
    await onTop("Example Role 2");
    expect(screen.queryByTestId("deck-hint")).toBeNull();
    first.app.unmount();
    await open();
    expect(screen.queryByTestId("deck-hint")).toBeNull();
  });

  it("shows no hint with reduced motion, where the card is not dragged", async () => {
    reducedMotion(true);
    await open();
    expect(screen.queryByTestId("deck-hint")).toBeNull();
  });
});

describe("pages and the empty deck", () => {
  it("reads the next page before the last card", async () => {
    const cards = Array.from({ length: 5 }, (_, i) => makeCard(i + 1));
    const { deck } = await open(cards, { pageSize: 3 });
    expect(screen.getByText("5 postings left")).toBeVisible();
    await userEvent.click(passButton());
    await waitFor(() => {
      expect(deck.calls).toContain("GET deck ?cursor=3");
    });
    await onTop("Example Role 2");
  });

  it("names the person's threshold with the two links", async () => {
    withPostingsAndSkills();
    fakeDeck([], { minFit: 82 });
    renderApp("/discover");
    expect(
      await screen.findByText("Nothing new above your threshold of 82."),
    ).toBeVisible();
    expect(
      screen.getByRole("link", { name: "Find new postings" }),
    ).toHaveAttribute("href", "/jobs?find=1");
    expect(
      screen.getByRole("link", { name: "Search options" }),
    ).toHaveAttribute("href", "/settings/search");
  });

  it("shows no Pass, Like, Undo last or keys without a card", async () => {
    finePointer(true);
    withPostingsAndSkills();
    fakeDeck([]);
    renderApp("/discover");
    expect(
      await screen.findByText("Nothing new above your threshold of 70."),
    ).toBeVisible();
    expect(screen.queryByTestId("deck-controls")).toBeNull();
    for (const name of ["Pass", "Like", /Undo last/])
      expect(screen.queryByRole("button", { name })).toBeNull();
    expect(screen.queryByTestId("deck-keys")).toBeNull();
  });

  it("says there is no posting yet and opens Find jobs", async () => {
    fakeJobsApi([]);
    fakeProfile();
    fakeDeck([]);
    renderApp("/discover");
    expect(await screen.findByText("No postings yet.")).toBeVisible();
    expect(screen.getByRole("link", { name: "Find jobs" })).toHaveAttribute(
      "href",
      "/jobs?find=1",
    );
    expect(
      screen.queryByText(/Nothing new above your threshold/),
    ).not.toBeInTheDocument();
  });

  it("says a profile without skills keeps every posting under the threshold", async () => {
    fakeJobsApi([makeJob(1)]);
    fakeProfile({});
    fakeDeck([], { minFit: 70 });
    renderApp("/discover");
    expect(
      await screen.findByText(
        "Your profile has no skills yet, so new postings score close to 0 and stay under your threshold of 70.",
      ),
    ).toBeVisible();
    expect(
      screen.getByRole("link", { name: "Add your skills" }),
    ).toHaveAttribute("href", "/profile?tab=skills");
    expect(screen.getByText(/Rescore all postings/)).toBeVisible();
  });

  it("empties while open when the last card is swiped", async () => {
    await open([makeCard(1)]);
    await userEvent.click(likeButton());
    expect(
      await screen.findByText("Nothing new above your threshold of 70."),
    ).toBeVisible();
  });
});

describe("filters", () => {
  it("live under Advanced and read the deck again with them", async () => {
    const { deck } = await open();
    await userEvent.click(screen.getByRole("button", { name: "Advanced" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "Permanent" }));
    await userEvent.selectOptions(
      screen.getByLabelText("Remote or on site"),
      "remote",
    );
    await userEvent.selectOptions(
      screen.getByLabelText("Source"),
      "greenhouse",
    );
    await waitFor(() => {
      expect(deck.calls).toContain(
        "GET deck ?type%5B%5D=CDI&remote=remote&source=greenhouse",
      );
    });
  });

  it("keep the arrow keys for a focused filter box: they swipe nothing", async () => {
    const { deck } = await open();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Advanced" }));
    const box = screen.getByRole("checkbox", { name: "Permanent" });
    box.focus();
    await user.keyboard("{ArrowRight}{ArrowLeft}");
    expect(deck.calls.some((call) => call.startsWith("POST"))).toBe(false);
    // A tap on the box's words ticks it too.
    await user.click(screen.getByText("Permanent", { selector: "label" }));
    expect(box).toBeChecked();
  });
});

describe("the app shell", () => {
  it("has the Discover link", async () => {
    await open();
    expect(
      within(screen.getByRole("navigation", { name: "Main" })).getByRole(
        "link",
        {
          name: "Discover",
        },
      ),
    ).toHaveAttribute("href", "/discover");
  });
});
