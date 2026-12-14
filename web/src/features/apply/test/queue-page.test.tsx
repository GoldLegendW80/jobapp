import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { fakeAnswer, leftAnswer } from "@/test/apply";
import { fakeQueue, queueItem } from "@/test/apply-queue";
import { fakeSession, member } from "@/test/auth";
import { connected, fakeScreens, fakeWindows, windowIn } from "@/test/browser";
import { makeDetail } from "@/test/jobs";
import { renderApp } from "@/test/render";
import { server } from "@/test/server";

const PATH = "/applications";
/** A separator dash: an em dash, an en dash, or a hyphen between spaces. */
const SEPARATOR = /[–—]| - /;

const card = (title: string) =>
  screen.getByRole("article", { name: new RegExp(title) });
const section = (name: RegExp) => screen.getByRole("region", { name });

beforeEach(() => {
  fakeSession(member);
});

describe("the review queue page", () => {
  it("lists what waits for the person first, then what is under way", async () => {
    fakeQueue([
      queueItem(1, "ready", {
        title: "Robotics Engineer",
        company: "Example Robotics",
        shot_id: "shot-1",
        left: 2,
        required_left: 0,
        documents: {
          cv: { number: 3, fit: "one_page", corrections: 0 },
          letter: { number: 2, fit: "overflow", corrections: 1 },
        },
        documents_review: true,
        reason: {
          code: "documents_changed",
          sentence:
            "A newer version of your documents was written after this form was filled, so nothing was sent.",
        },
      }),
      queueItem(2, "queued", {
        title: "Field Engineer",
        needs: "documents:writing",
        documents: {},
      }),
    ]);
    renderApp(PATH);

    const waiting = await screen.findByRole("region", {
      name: "Waiting for you (1)",
    });
    const ready = await within(waiting).findByRole("article", {
      name: /Robotics Engineer/,
    });
    expect(
      within(ready).getByRole("link", { name: "Robotics Engineer" }),
    ).toHaveAttribute("href", `/jobs/${queueItem(1, "ready").posting_id}`);
    expect(ready).toHaveTextContent("Example Robotics");
    expect(ready).toHaveTextContent("waiting for your approval");
    expect(ready).toHaveTextContent("Review these documents before approval.");
    expect(ready).toHaveTextContent(
      "Why it came back: A newer version of your documents was written",
    );
    const documents = within(ready).getByRole("region", { name: "Documents" });
    expect(
      within(documents).getByRole("link", {
        name: "CV version 3: fits on one page",
      }),
    ).toHaveAttribute(
      "href",
      `/jobs/${queueItem(1, "ready").posting_id}/documents/cv`,
    );
    within(documents).getByRole("link", {
      name: "Letter version 2: runs over one page, 1 correction to look at",
    });
    expect(ready).toHaveTextContent("2 fields left for you, all optional.");
    within(ready).getByRole("img", { name: "The form before the click" });

    const underWay = section(/Under way \(1\)/);
    const queued = within(underWay).getByRole("article", {
      name: /Field Engineer/,
    });
    expect(queued).toHaveTextContent(
      "Waiting for your CV and letter to be written.",
    );
    expect(queued).toHaveTextContent(
      "The documents show here once the form is filled.",
    );
    within(queued).getByRole("button", { name: "Cancel application" });
    expect(
      within(queued).queryByRole("button", { name: "Approve and submit" }),
    ).toBeNull();
    expect(document.title).toMatch(/^Applications ·/);
    expect(document.body.textContent).not.toMatch(SEPARATOR);
  });

  it("asks a look at the documents in Review first only", async () => {
    const documents = {
      cv: { number: 2, fit: "one_page", corrections: 0 },
      letter: { number: 2, fit: "overflow", corrections: 2 },
    };
    // documents_review true as an api before 2026-11-09 sent it for every mode.
    fakeQueue([
      queueItem(1, "filling", {
        mode: "direct",
        title: "Field Engineer",
        documents,
        documents_review: true,
      }),
      queueItem(2, "held", {
        mode: "full_auto",
        title: "Robotics Engineer",
        hold_until: "2026-11-09T10:15:00Z",
        documents,
        documents_review: true,
      }),
      queueItem(3, "ready", {
        title: "Data Engineer",
        documents,
        documents_review: true,
      }),
    ]);
    renderApp(PATH);

    const underWay = await screen.findByRole("region", {
      name: /Under way \(2\)/,
    });
    for (const title of [/Field Engineer/, /Robotics Engineer/]) {
      const sent = within(underWay).getByRole("article", { name: title });
      expect(sent).not.toHaveTextContent("Review these documents");
      expect(sent).not.toHaveTextContent("to look at");
      const letter = within(sent).getByRole("link", {
        name: "Letter version 2: runs over one page",
      });
      expect(letter.closest("li")).not.toHaveClass("text-warning");
    }
    const review = card("Data Engineer");
    expect(review).toHaveTextContent("Review these documents before approval.");
    const letter = within(review).getByRole("link", {
      name: "Letter version 2: runs over one page, 2 corrections to look at",
    });
    expect(letter.closest("li")).toHaveClass("text-warning");
  });

  it("edits an answer, then approves the form as it is now", async () => {
    const item = queueItem(1, "ready", { left: 1, required_left: 1 });
    const api = fakeQueue([item], {
      [item.id]: [
        fakeAnswer("email", "Email", "e2e-alex@example.org"),
        leftAnswer("why", "Why Example Robotics?", { required: true }),
      ],
    });
    const user = userEvent.setup();
    renderApp(PATH);
    const ready = await screen.findByRole("article", {
      name: /Robotics Engineer 1/,
    });

    // A required field is left: the answers are open and Approve waits for it.
    const toggle = within(ready).getByRole("button", {
      name: "Hide the answers",
    });
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    const approve = within(ready).getByRole("button", {
      name: "Approve and submit",
    });
    await within(ready).findByText(/Answer Why Example Robotics\? first/);
    expect(approve).toBeDisabled();

    await user.type(
      within(ready).getByRole("textbox", {
        name: "Answer for Why Example Robotics?",
      }),
      "I build agents.",
    );
    expect(approve).toBeDisabled();
    await within(ready).findByText(/Save your answers first/);
    await user.click(
      within(ready).getByRole("button", { name: "Save answer" }),
    );
    await waitFor(() => {
      expect(approve).toBeEnabled();
    });
    expect(api.puts).toEqual([
      { id: item.id, field: "why", value: "I build agents." },
    ]);
    // The queue now reads nothing required left: the answers stay open under the person's hands.
    await waitFor(() => {
      expect(within(ready).queryByText(/field left for you/)).toBeNull();
    });
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(within(ready).getByText("I build agents.")).toBeVisible();

    await user.click(approve);
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent(
      "Submit this application to Example Robotics for Robotics Engineer 1?",
    );
    expect(dialog).toHaveTextContent("CV version 3");
    expect(dialog).toHaveTextContent("Letter version 2");
    await user.click(
      within(dialog).getByRole("button", { name: "Approve and submit" }),
    );

    // The hash of the form after the answer, never the first one.
    await waitFor(() => {
      expect(api.approves).toEqual([
        { id: item.id, hash: `hash-${item.id}-2` },
      ]);
    });
    const underWay = await screen.findByRole("region", {
      name: "Under way (1)",
    });
    await within(underWay).findByText(/Approved\. The form is filled again/);
  });

  it.each([
    [
      409,
      "not_editable",
      "The answers of this application can no longer be changed.",
    ],
    [422, "wrong_type", "This answer does not fit the question."],
    [409, "stale", "This answer changed on another page."],
    [
      422,
      "email_subject",
      "Use an email subject of at most 998 characters on one line.",
    ],
  ] as const)(
    "keeps an unsaved answer and explains a %s refusal",
    async (status, code, detail) => {
      const item = queueItem(1, "ready", { left: 1, required_left: 1 });
      fakeQueue([item], {
        [item.id]: [
          leftAnswer("why", "Why Example Robotics?", { required: true }),
        ],
      });
      server.use(
        http.put("*/api/applications/:id/answers/:field", () =>
          HttpResponse.json({ detail, code }, { status }),
        ),
      );
      const user = userEvent.setup();
      renderApp(PATH);
      const ready = await screen.findByRole("article", {
        name: /Robotics Engineer 1/,
      });
      const answer = await within(ready).findByRole("textbox", {
        name: "Answer for Why Example Robotics?",
      });
      await user.type(answer, "I build agents.");
      await user.click(
        within(ready).getByRole("button", { name: "Save answer" }),
      );
      await within(ready).findByText(detail);
      expect(answer).toHaveValue("I build agents.");
    },
  );

  it("keeps an unsaved answer, and Approve waiting for it, while the answers are folded", async () => {
    const item = queueItem(1, "ready", { left: 1, required_left: 1 });
    const api = fakeQueue([item], {
      [item.id]: [
        fakeAnswer("email", "Email", "e2e-alex@example.org"),
        leftAnswer("why", "Why Example Robotics?", { required: true }),
      ],
    });
    const user = userEvent.setup();
    renderApp(PATH);
    const ready = await screen.findByRole("article", {
      name: /Robotics Engineer 1/,
    });
    const toggle = within(ready).getByRole("button", {
      name: "Hide the answers",
    });
    const panel = document.getElementById(
      toggle.getAttribute("aria-controls") ?? "",
    );
    expect(panel).not.toBeNull();
    const answer = await within(ready).findByRole("textbox", {
      name: "Answer for Why Example Robotics?",
    });
    expect(panel).toContainElement(answer);
    await user.type(answer, "I build agents.");
    await within(ready).findByText(/Save your answers first/);

    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(toggle).toHaveAccessibleName("Review the answers");
    expect(panel).not.toBeVisible();
    // Folded, the typed answer is still there: Approve keeps waiting for it to be saved.
    expect(answer).toHaveValue("I build agents.");
    expect(
      within(ready).getByRole("button", { name: "Approve and submit" }),
    ).toBeDisabled();
    expect(ready).toHaveTextContent(/Save your answers first/);

    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(panel).toBeVisible();
    expect(
      within(ready).getByRole("textbox", {
        name: "Answer for Why Example Robotics?",
      }),
    ).toHaveValue("I build agents.");
    expect(api.puts).toEqual([]);
  });

  it("moves focus to the next queue card after approval", async () => {
    const first = queueItem(1, "ready");
    const second = queueItem(2, "ready");
    fakeQueue([first, second], {
      [first.id]: [fakeAnswer("email", "Email", "e2e-alex@example.org")],
      [second.id]: [fakeAnswer("email", "Email", "e2e-alex@example.org")],
    });
    const user = userEvent.setup();
    renderApp(PATH);
    const firstCard = await screen.findByRole("article", {
      name: /Robotics Engineer 1/,
    });
    await user.click(
      within(firstCard).getByRole("button", { name: "Approve and submit" }),
    );
    await user.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Approve and submit",
      }),
    );
    await waitFor(() => {
      expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    });
    await waitFor(() => {
      expect(
        screen.getByRole("heading", { name: "Robotics Engineer 2" }),
      ).toHaveFocus();
    });
  });

  it("shows the form as it is now when the approval is stale, and sends the new hash", async () => {
    const item = queueItem(1, "ready");
    const api = fakeQueue([item], {
      [item.id]: [fakeAnswer("email", "Email", "e2e-alex@example.org")],
    });
    api.stale = [fakeAnswer("email", "Email", "e2e-other@example.org")];
    const user = userEvent.setup();
    renderApp(PATH);
    const ready = await screen.findByRole("article", {
      name: /Robotics Engineer 1/,
    });
    const approve = within(ready).getByRole("button", {
      name: "Approve and submit",
    });
    await waitFor(() => {
      expect(approve).toBeEnabled();
    });
    await user.click(approve);
    await user.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Approve and submit",
      }),
    );
    await within(ready).findByText(/changed since you looked/);
    await within(ready).findByText("e2e-other@example.org");
    expect(
      within(ready).getByRole("button", { name: "Hide the answers" }),
    ).toHaveAttribute("aria-expanded", "true");

    await user.click(approve);
    await user.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Approve and submit",
      }),
    );
    await waitFor(() => {
      expect(api.approves.map((one) => one.hash)).toEqual([
        `hash-${item.id}-1`,
        `hash-${item.id}-2`,
      ]);
    });
  });

  it("rejects after a confirmation, and skips the posting only when asked", async () => {
    const api = fakeQueue([
      queueItem(1, "ready"),
      queueItem(2, "needs_person"),
    ]);
    const user = userEvent.setup();
    renderApp(PATH);
    const first = await screen.findByRole("article", {
      name: /Robotics Engineer 1/,
    });

    // "Not yet" sends nothing.
    await user.click(within(first).getByRole("button", { name: "Reject" }));
    let dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent(
      "Reject the application to Example Robotics for Robotics Engineer 1?",
    );
    await user.click(within(dialog).getByRole("button", { name: "Not yet" }));
    expect(api.rejects).toEqual([]);

    await user.click(within(first).getByRole("button", { name: "Reject" }));
    dialog = await screen.findByRole("alertdialog");
    const skip = within(dialog).getByRole("checkbox", {
      name: /Skip this posting too/,
    });
    expect(skip).not.toBeChecked();
    await user.click(skip);
    await user.click(within(dialog).getByRole("button", { name: "Reject" }));
    await screen.findByText(
      "Rejected Robotics Engineer 1 at Example Robotics, and the posting is skipped. Nothing was sent.",
    );
    await waitFor(() => {
      expect(
        screen.queryByRole("article", { name: /Robotics Engineer 1/ }),
      ).toBeNull();
    });
    expect(
      screen.getByRole("heading", { level: 1, name: "Applications" }),
    ).toHaveFocus();

    // The next one opens with the box clear again: skipping is never carried over.
    const second = card("Robotics Engineer 2");
    expect(
      within(second).queryByRole("button", { name: "Approve and submit" }),
    ).toBeNull();
    // The title opens the posting, no second button to it.
    expect(
      within(second).getAllByRole("link", { name: "Robotics Engineer 2" }),
    ).toHaveLength(1);
    expect(
      within(second).queryByRole("link", { name: "Open the posting" }),
    ).toBeNull();
    await user.click(within(second).getByRole("button", { name: "Reject" }));
    dialog = await screen.findByRole("alertdialog");
    expect(
      within(dialog).getByRole("checkbox", { name: /Skip this posting too/ }),
    ).not.toBeChecked();
    await user.click(within(dialog).getByRole("button", { name: "Reject" }));
    await screen.findByText(
      "Rejected Robotics Engineer 2 at Example Robotics. Nothing was sent.",
    );
    expect(api.rejects).toEqual([
      { id: queueItem(1, "ready").id, skip_posting: true },
      { id: queueItem(2, "ready").id, skip_posting: false },
    ]);
    await screen.findByText(/Your queue is empty/);
  });

  it("a Reject of a run that traced a step act says the site may have it, and the toast too", async () => {
    const api = fakeQueue([queueItem(3, "ready", { stepped: true })]);
    api.rejectedAs = "submit_unknown";
    const user = userEvent.setup();
    renderApp(PATH);
    const ready = await screen.findByRole("article", {
      name: /Robotics Engineer 3/,
    });
    await user.click(within(ready).getByRole("button", { name: "Reject" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent(
      "A step was already clicked, so the site may have it.",
    );
    expect(dialog).not.toHaveTextContent("Nothing is sent, and");
    await user.click(within(dialog).getByRole("button", { name: "Reject" }));
    await screen.findByText(
      "Stopped Robotics Engineer 3 at Example Robotics. It may have been sent: check the site or your mail.",
    );
    expect(
      screen.queryByText(
        "Rejected Robotics Engineer 3 at Example Robotics. Nothing was sent.",
      ),
    ).toBeNull();
  });

  it("a Cancel of a ready item whose run traced a step act says the site may have it", async () => {
    fakeQueue([queueItem(1, "ready", { stepped: true })]);
    const user = userEvent.setup();
    renderApp(PATH);
    const ready = await screen.findByRole("article", {
      name: /Robotics Engineer 1/,
    });
    await user.click(
      within(ready).getByRole("button", { name: "Cancel application" }),
    );
    expect(await screen.findByRole("alertdialog")).toHaveTextContent(
      "A send button was already clicked, so the site may have it.",
    );
  });

  it("shows the api's sentence when a decision is refused", async () => {
    const api = fakeQueue([queueItem(1, "ready")]);
    api.next = {
      detail: "This application can no longer be stopped or rejected.",
      code: "not_cancellable",
    };
    const user = userEvent.setup();
    renderApp(PATH);
    const ready = await screen.findByRole("article", {
      name: /Robotics Engineer 1/,
    });
    await user.click(within(ready).getByRole("button", { name: "Reject" }));
    await user.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Reject",
      }),
    );
    await within(ready).findByText(
      "This application can no longer be stopped or rejected.",
    );
  });

  it("cancels an item under way after a confirmation", async () => {
    const item = queueItem(1, "filling");
    const api = fakeQueue([item]);
    const user = userEvent.setup();
    renderApp(PATH);
    const filling = await screen.findByRole("article", {
      name: /Robotics Engineer 1/,
    });
    await user.click(
      within(filling).getByRole("button", { name: "Cancel application" }),
    );
    const dialog = await screen.findByRole("alertdialog");
    await user.click(
      within(dialog).getByRole("button", { name: "Cancel the application" }),
    );
    await screen.findByText(/Your queue is empty/);
    expect(api.cancels).toEqual([item.id]);
  });

  it("cancels after a send button with the sentence that it may have been sent", async () => {
    const item = queueItem(1, "submitting", { mode: "direct" });
    const api = fakeQueue([item]);
    const user = userEvent.setup();
    renderApp(PATH);
    const sending = await screen.findByRole("article", {
      name: /Robotics Engineer 1/,
    });
    await user.click(
      within(sending).getByRole("button", { name: "Cancel application" }),
    );
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent(
      "A send button was already clicked, so the site may have it.",
    );
    await user.click(
      within(dialog).getByRole("button", { name: "Cancel the application" }),
    );
    expect(
      await screen.findByText(
        "Stopped Robotics Engineer 1 at Example Robotics. It may have been sent: check the site or your mail.",
      ),
    ).toBeInTheDocument();
    expect(api.cancels).toEqual([item.id]);
    // It waits for the person's word now, with "It was not sent" among its decisions.
    const waiting = await screen.findByRole("region", {
      name: "Waiting for you (1)",
    });
    const unknown = within(waiting).getByRole("article", {
      name: /Robotics Engineer 1/,
    });
    expect(unknown).toHaveTextContent(
      "You stopped it after a send button had been clicked. Check the site or your mail.",
    );
    await user.click(
      within(unknown).getByRole("button", { name: "It was not sent" }),
    );
    const ask = await screen.findByRole("alertdialog");
    expect(ask).toHaveTextContent(
      "Only do this if you checked the site or your mail and found nothing.",
    );
    await user.click(
      within(ask).getByRole("button", { name: "It was not sent" }),
    );
    await screen.findByText(/Your queue is empty/);
    expect(api.decisions).toEqual([{ id: item.id, action: "not-sent" }]);
    expect(document.body.textContent).not.toMatch(SEPARATOR);
  });

  it("cancels all under way after one confirmation naming each and what may have been sent", async () => {
    const queued = queueItem(1, "queued", { title: "Field Engineer" });
    const sending = queueItem(2, "submitting", {
      mode: "direct",
      title: "Data Engineer",
    });
    const held = queueItem(3, "held", {
      mode: "full_auto",
      title: "Platform Engineer",
      hold_until: "2099-01-01T00:00:00Z",
    });
    const ready = queueItem(4, "ready", { title: "Agents Engineer" });
    const api = fakeQueue([queued, sending, held, ready]);
    const user = userEvent.setup();
    renderApp(PATH);
    const underWay = await screen.findByRole("region", {
      name: /Under way \(3\)/,
    });
    await user.click(
      within(underWay).getByRole("button", { name: "Cancel all (3)" }),
    );
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent("Cancel 3 applications?");
    const named = within(dialog).getByRole("list", {
      name: "Applications to cancel",
    });
    const rows = within(named).getAllByRole("listitem");
    expect(rows.map((row) => row.textContent)).toEqual([
      "Example Robotics, Field EngineerNot sent yet.",
      "Example Robotics, Data EngineerMay already have been sent: a send button was clicked.",
      "Example Robotics, Platform EngineerNot sent yet.",
    ]);
    expect(dialog.textContent).not.toMatch(SEPARATOR);
    // An item that ends meanwhile is left out by the api, with its sentence.
    api.items = api.items.filter((one) => one.id !== held.id);
    await user.click(
      within(dialog).getByRole("button", { name: "Cancel all 3" }),
    );
    const said = await screen.findByRole("list", { name: "Cancel all" });
    expect(
      within(said)
        .getAllByRole("listitem")
        .map((line) => line.textContent),
    ).toEqual([
      "Example Robotics, Field Engineer: cancelled, nothing was sent.",
      "Example Robotics, Data Engineer: stopped, but it may have been sent. Check the site or your mail.",
      "Example Robotics, Platform Engineer: not cancelled. This application can no longer be stopped or rejected.",
    ]);
    expect(api.cancelAlls).toEqual([[queued.id, sending.id, held.id]]);
    expect(api.cancels).toEqual([]);
    expect(api.items.map((one) => one.id)).toEqual([sending.id, ready.id]);
  });

  it("offers no Cancel all for one item under way: its own Cancel stops it", async () => {
    fakeQueue([queueItem(1, "filling"), queueItem(2, "ready")]);
    renderApp(PATH);
    const underWay = await screen.findByRole("region", {
      name: /Under way \(1\)/,
    });
    await within(underWay).findByRole("button", { name: "Cancel application" });
    expect(
      within(underWay).queryByRole("button", { name: /Cancel all/ }),
    ).toBeNull();
  });

  it("says what the page is for, and promises no review that one click Apply does not make", async () => {
    fakeQueue([queueItem(1, "ready")]);
    renderApp(PATH);
    await screen.findByRole("article", { name: /Robotics Engineer 1/ });
    await waitFor(() => {
      expect(screen.getByTestId("queue-intro")).toHaveTextContent(
        /^Your applications\. Anything that needs your answer or approval waits here\.$/,
      );
    });
    expect(document.body.textContent).not.toMatch(
      /Nothing is sent until you approve it|Your review queue/,
    );
  });

  it("offers It was sent and Try again on an item the app could not confirm, each after a confirmation", async () => {
    const item = queueItem(1, "submit_unknown");
    const api = fakeQueue([item, queueItem(2, "submit_unknown")]);
    const user = userEvent.setup();
    renderApp(PATH);
    const unknown = await screen.findByRole("article", {
      name: /Robotics Engineer 1/,
    });
    expect(unknown).toHaveTextContent("We could not confirm this application.");
    // The title opens the posting, no second button to it.
    expect(
      within(unknown).getAllByRole("link", { name: "Robotics Engineer 1" }),
    ).toHaveLength(1);
    expect(
      within(unknown).queryByRole("link", { name: "Open the posting" }),
    ).toBeNull();

    // "Not yet" sends nothing.
    await user.click(
      within(unknown).getByRole("button", { name: "It was sent" }),
    );
    let dialog = await screen.findByRole("alertdialog", {
      name: "Mark this application as submitted?",
    });
    expect(dialog).toHaveTextContent(
      "Only do this if you saw the confirmation.",
    );
    await user.click(within(dialog).getByRole("button", { name: "Not yet" }));
    expect(api.decisions).toEqual([]);

    await user.click(
      within(unknown).getByRole("button", { name: "It was sent" }),
    );
    dialog = await screen.findByRole("alertdialog");
    await user.click(
      within(dialog).getByRole("button", { name: "Mark as submitted" }),
    );
    await screen.findByText(
      "Recorded Robotics Engineer 1 at Example Robotics as submitted.",
    );
    await waitFor(() => {
      expect(
        screen.queryByRole("article", { name: /Robotics Engineer 1/ }),
      ).toBeNull();
    });
    expect(
      screen.getByRole("heading", { level: 1, name: "Applications" }),
    ).toHaveFocus();

    const second = card("Robotics Engineer 2");
    await user.click(within(second).getByRole("button", { name: "Try again" }));
    dialog = await screen.findByRole("alertdialog", {
      name: "Fill and approve again?",
    });
    expect(dialog).toHaveTextContent(
      "If the first one went through, the company may receive two applications.",
    );
    await user.click(
      within(dialog).getByRole("button", { name: "Fill and approve again" }),
    );
    await within(second).findByRole("button", { name: "Approve and submit" });
    expect(api.decisions).toEqual([
      { id: item.id, action: "submitted" },
      { id: queueItem(2, "x").id, action: "retry" },
    ]);
  });

  it("offers Try again, not It was sent, on an item the site refused", async () => {
    const item = queueItem(1, "refused_by_site");
    const api = fakeQueue([item]);
    const user = userEvent.setup();
    renderApp(PATH);
    const refused = await screen.findByRole("article", {
      name: /Robotics Engineer 1/,
    });
    expect(refused).toHaveTextContent("The site showed errors after the click");
    expect(
      within(refused).queryByRole("button", { name: "It was sent" }),
    ).toBeNull();
    // The title opens the posting, no second button to it.
    expect(
      within(refused).getAllByRole("link", { name: "Robotics Engineer 1" }),
    ).toHaveLength(1);
    expect(
      within(refused).queryByRole("link", { name: "Open the posting" }),
    ).toBeNull();
    await user.click(
      within(refused).getByRole("button", { name: "Try again" }),
    );
    await user.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Fill and approve again",
      }),
    );
    await within(refused).findByRole("button", { name: "Approve and submit" });
    expect(api.decisions).toEqual([{ id: item.id, action: "retry" }]);
  });

  it("shows the api's sentence when Try again is refused, and keeps the card", async () => {
    const api = fakeQueue([queueItem(1, "submit_unknown")]);
    api.next = {
      detail: "This application changed meanwhile. Read it again.",
      code: "state_changed",
    };
    const user = userEvent.setup();
    renderApp(PATH);
    const unknown = await screen.findByRole("article", {
      name: /Robotics Engineer 1/,
    });
    await user.click(
      within(unknown).getByRole("button", { name: "Try again" }),
    );
    await user.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Fill and approve again",
      }),
    );
    await within(unknown).findByText(
      "This application changed meanwhile. Read it again.",
    );
    expect(
      within(unknown).getByRole("button", { name: "It was sent" }),
    ).toBeEnabled();
  });

  it("offers a retry when the queue cannot be loaded", async () => {
    let calls = 0;
    server.use(
      http.get("*/api/apply/queue", () => {
        calls += 1;
        return calls === 1
          ? HttpResponse.json({ detail: "boom" }, { status: 500 })
          : HttpResponse.json({ items: [], waiting_on_you: 0 });
      }),
    );
    const user = userEvent.setup();
    renderApp(PATH);
    await screen.findByText(/The queue could not be loaded/);
    await user.click(screen.getByRole("button", { name: "Retry" }));
    await screen.findByText(/Your queue is empty/);
    expect(
      within(screen.getByRole("main")).getByRole("link", { name: "Open Jobs" }),
    ).toHaveAttribute("href", "/jobs");
  });
});

/** The person's fill, waiting for them to sign in (browser B12a's state in GET /api/browser). */
const FILL_SIGNIN = {
  id: "0b6f7c1e-4a43-4f0e-9a51-1f2f3c4d5e6f",
  purpose: "apply_fill",
  automation: true,
  state: "waiting_person",
  wait_reason: "signin",
  wait_host: "jobs.example.org",
  wait_deadline: "2026-10-20T10:30:00Z",
  wait_minutes_left: 12,
  started_at: "2026-10-20T10:00:00Z",
  active_s: 40,
  max_s: 900,
  application_id: queueItem(1, "filling").id,
  slot: 0,
};
const FILL_ACTIVE = {
  ...FILL_SIGNIN,
  state: "active",
  wait_reason: null,
  wait_host: null,
  wait_deadline: null,
  wait_minutes_left: null,
};

const browserOf = (lease: object, holder: "you" | "other" = "you") => ({
  available: true,
  profile: { exists: true, size_bytes: 0, last_used_at: null },
  lease,
  holder,
  queue: [],
});
/** Application 2's fill beside application 1's, in the second window of the person's browser. */
const SECOND_FILL = {
  ...FILL_ACTIVE,
  id: "1c7a8d2f-5b54-4a1f-8b62-2a3b4c5d6e7f",
  purpose: "apply_agent",
  application_id: queueItem(2, "filling").id,
  slot: 1,
};
const twoFills = (first: object) => ({
  ...browserOf(first),
  slots: [first, SECOND_FILL],
});

describe("a sign in wall in the queue", () => {
  it("offers the later sign in on the card, and none of the answers read behind the wall", async () => {
    const item = queueItem(1, "needs_person", { needs: "signin", left: 2 });
    const api = fakeQueue([item], {
      [item.id]: [
        leftAnswer("email", "Email"),
        leftAnswer("password", "Password"),
      ],
    });
    renderApp(PATH);
    const card = await screen.findByRole("article", {
      name: /Robotics Engineer 1/,
    });
    const banner = within(card).getByRole("region", {
      name: "Sign in to boards.example.org",
    });
    expect(banner).toHaveTextContent(
      "Needs you: sign in to boards.example.org",
    );
    within(banner).getByRole("button", {
      name: "Open the live view to sign in",
    });
    expect(
      within(card).queryByRole("button", { name: /the answers/ }),
    ).toBeNull();
    expect(within(card).queryByRole("textbox")).toBeNull();
    expect(card).not.toHaveTextContent(/left for you/);
    expect(api.reads).toBe(0);
  });

  it("shows the hand off of the fill that waits for the person's sign in", async () => {
    const state = { browser: browserOf(FILL_SIGNIN) };
    let done = 0;
    server.use(
      http.get("*/api/browser", () => HttpResponse.json(state.browser)),
      http.post("*/api/browser/handoff/done", () => {
        done += 1;
        state.browser = browserOf(FILL_ACTIVE);
        return new HttpResponse(null, { status: 204 });
      }),
    );
    fakeQueue([queueItem(1, "filling")]);
    const user = userEvent.setup();
    renderApp(PATH);
    const card = await screen.findByRole("article", {
      name: /Robotics Engineer 1/,
    });
    const banner = await within(card).findByRole("region", {
      name: "Sign in to jobs.example.org",
    });
    within(banner).getByRole("button", { name: "Open the live view" });
    await user.click(
      within(banner).getByRole("button", { name: "I'm signed in" }),
    );
    await waitFor(() => {
      expect(
        within(card).queryByRole("region", { name: /Sign in to/ }),
      ).toBeNull();
    });
    expect(done).toBe(1);
  });

  it.each([
    ["another person's lease", browserOf(FILL_SIGNIN, "other")],
    [
      "the submit's lease",
      browserOf({ ...FILL_SIGNIN, purpose: "apply_submit" }),
    ],
    ["a fill that waits for nobody", browserOf(FILL_ACTIVE)],
  ])("shows no hand off on a filling card for %s", async (_, browser) => {
    let asked = 0;
    server.use(
      http.get("*/api/browser", () => {
        asked += 1;
        return HttpResponse.json(browser);
      }),
    );
    fakeQueue([queueItem(1, "filling")]);
    renderApp(PATH);
    const card = await screen.findByRole("article", {
      name: /Robotics Engineer 1/,
    });
    await waitFor(() => {
      expect(asked).toBeGreaterThan(0);
    });
    expect(
      within(card).queryByRole("region", { name: /Sign in to/ }),
    ).toBeNull();
  });
});

describe("two fills of the person at once", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows the sign in hand off only on the card whose fill waits for it", async () => {
    server.use(
      http.get("*/api/browser", () => HttpResponse.json(twoFills(FILL_SIGNIN))),
    );
    fakeQueue([queueItem(1, "filling"), queueItem(2, "filling")]);
    renderApp(PATH);
    const first = await screen.findByRole("article", {
      name: /Robotics Engineer 1/,
    });
    await within(first).findByRole("region", {
      name: "Sign in to jobs.example.org",
    });
    expect(
      within(card("Robotics Engineer 2")).queryByRole("region", {
        name: /Sign in to/,
      }),
    ).toBeNull();
  });

  it("opens the second window from the card of a fill alone in it that waits for a sign in", async () => {
    const { opened } = fakeWindows();
    const alone = {
      ...FILL_SIGNIN,
      id: SECOND_FILL.id,
      application_id: SECOND_FILL.application_id,
      slot: 1,
    };
    server.use(
      http.get("*/api/browser", () =>
        HttpResponse.json({ ...browserOf(alone), slots: [alone] }),
      ),
    );
    fakeQueue([queueItem(1, "filling"), queueItem(2, "filling")]);
    const user = userEvent.setup();
    renderApp(PATH);
    const second = await screen.findByRole("article", {
      name: /Robotics Engineer 2/,
    });
    const banner = await within(second).findByRole("region", {
      name: "Sign in to jobs.example.org",
    });
    expect(
      within(card("Robotics Engineer 1")).queryByRole("region", {
        name: /Sign in to/,
      }),
    ).toBeNull();
    await user.click(
      within(banner).getByRole("button", { name: "Open the live view" }),
    );
    await waitFor(() => {
      expect(opened).toHaveLength(1);
    });
    expect(windowIn(opened, banner)).toBe(1);
  });

  it("shows both fills behind Watch the browser, each in its own window under its own name", async () => {
    const { opened } = fakeWindows();
    server.use(
      http.get("*/api/browser", () => HttpResponse.json(twoFills(FILL_ACTIVE))),
    );
    fakeQueue([queueItem(1, "filling"), queueItem(2, "filling")]);
    renderApp(PATH);
    const under = await screen.findByRole("region", { name: /^Under way/ });
    await userEvent
      .setup()
      .click(within(under).getByRole("button", { name: "Watch the browser" }));
    const views = await within(under).findByRole("list", {
      name: "Applications in your browser",
    });
    await waitFor(() => {
      expect(opened).toHaveLength(2);
    });
    for (const [n, slot] of [
      [1, 0],
      [2, 1],
    ]) {
      const view = within(views).getByRole("region", {
        name: `Live view of your browser: Robotics Engineer ${String(n)}`,
      });
      expect(windowIn(opened, view)).toBe(slot);
    }
  });
});

describe("the app shell's Applications link", () => {
  it("shows how many wait for the person, and follows the queue page", async () => {
    const api = fakeQueue([
      queueItem(1, "ready"),
      queueItem(2, "submit_unknown"),
      queueItem(3, "filling"),
    ]);
    const user = userEvent.setup();
    renderApp("/runs");
    const nav = await screen.findByRole("navigation", { name: "Main" });
    const link = await within(nav).findByRole("link", {
      name: /^Applications\s*,\s*2 waiting for you$/,
    });
    expect(link).toHaveAttribute("href", PATH);

    await user.click(link);
    const first = await screen.findByRole("article", {
      name: /Robotics Engineer 1/,
    });
    await user.click(within(first).getByRole("button", { name: "Reject" }));
    await user.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Reject",
      }),
    );
    await within(nav).findByRole("link", {
      name: /^Applications\s*,\s*1 waiting for you$/,
    });
    expect(api.rejects).toHaveLength(1);
  });

  it("shows no count when nothing waits", async () => {
    renderApp("/runs");
    const nav = await screen.findByRole("navigation", { name: "Main" });
    expect(
      await within(nav).findByRole("link", { name: "Applications" }),
    ).toHaveAttribute("href", PATH);
  });
});

describe("the live views of the applications under way", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  const live = (title: string) => `Live view of your browser: ${title}`;

  it("shows the browser of the application being filled and of the one being sent, each named by its posting", async () => {
    const opened = fakeScreens();
    server.use(
      http.get("*/api/browser", () =>
        HttpResponse.json(browserOf(FILL_ACTIVE)),
      ),
    );
    fakeQueue([
      queueItem(1, "filling", { mode: "direct" }),
      queueItem(2, "approved"),
      queueItem(3, "ready"),
    ]);
    renderApp(PATH);
    const under = await screen.findByRole("region", { name: /^Under way/ });
    expect(
      within(under).queryByRole("list", {
        name: "Applications in your browser",
      }),
    ).toBeNull();
    await userEvent
      .setup()
      .click(within(under).getByRole("button", { name: "Watch the browser" }));
    const views = await within(under).findByRole("list", {
      name: "Applications in your browser",
    });
    expect(within(views).getAllByRole("listitem")).toHaveLength(2);
    await connected(opened);
    const filling = within(views).getByRole("region", {
      name: live("Robotics Engineer 1"),
    });
    expect(filling).toHaveTextContent("Example Robotics");
    within(filling).getByRole("button", { name: "Use the browser myself" });
    expect(
      within(views).getByRole("region", { name: live("Robotics Engineer 2") }),
    ).toHaveTextContent(
      "Your browser starts soon. Then you can watch the assistant send the form here.",
    );
  });

  /** Opens Watch the browser under Under way, and answers its list of views. */
  async function watchTheBrowser() {
    renderApp(PATH);
    const under = await screen.findByRole("region", { name: /^Under way/ });
    await userEvent
      .setup()
      .click(within(under).getByRole("button", { name: "Watch the browser" }));
    return within(under).findByRole("list", {
      name: "Applications in your browser",
    });
  }

  it.each([
    [
      "One click Apply's agent, sending",
      queueItem(1, "submitting", { mode: "direct" }),
      "apply_agent",
      "The assistant is sending the form. It may still fill a step or two first.",
    ],
    [
      "One click Apply's agent, filling",
      queueItem(1, "filling", { mode: "direct" }),
      "apply_agent",
      "The assistant is filling the form. It sends it by itself once it is filled.",
    ],
    [
      "Review first's agent, filling",
      queueItem(1, "filling", { mode: "review" }),
      "apply_review",
      "The assistant is filling the form. Then you check what it filled and confirm.",
    ],
  ])(
    "shows %s with Use the browser myself",
    async (_, item, purpose, sentence) => {
      const opened = fakeScreens();
      server.use(
        http.get("*/api/browser", () =>
          HttpResponse.json(
            browserOf({ ...FILL_ACTIVE, purpose, application_id: item.id }),
          ),
        ),
      );
      fakeQueue([item]);
      const views = await watchTheBrowser();
      await connected(opened);
      const view = within(views).getByRole("region", {
        name: live("Robotics Engineer 1"),
      });
      expect(await within(view).findByRole("status")).toHaveTextContent(
        sentence,
      );
      expect(
        within(view).getByRole("button", { name: "Use the browser myself" }),
      ).toBeEnabled();
      expect(view.textContent).not.toMatch(/Waiting|spaces out/);
    },
  );

  it.each(["approved", "submitting"])(
    "shows Review first's agent watch only once the person confirmed (%s)",
    async (state) => {
      const opened = fakeScreens();
      const item = queueItem(1, state, { mode: "review" });
      server.use(
        http.get("*/api/browser", () =>
          HttpResponse.json(
            browserOf({
              ...FILL_ACTIVE,
              purpose: "apply_review",
              application_id: item.id,
            }),
          ),
        ),
      );
      fakeQueue([item]);
      const views = await watchTheBrowser();
      const { screen: drawn } = await connected(opened);
      const view = within(views).getByRole("region", {
        name: live("Robotics Engineer 1"),
      });
      expect(await within(view).findByRole("status")).toHaveTextContent(
        "The app sends the form you confirmed. The assistant then reads the site's answer.",
      );
      expect(drawn.viewOnly).toBe(true);
      for (const name of ["Use the browser myself", "Keyboard"]) {
        expect(within(view).queryByRole("button", { name })).toBeNull();
      }
      expect(
        within(view).queryByLabelText("Type into your browser"),
      ).toBeNull();
    },
  );

  it("shows an approved form's submit lease watch only", async () => {
    const opened = fakeScreens();
    const item = queueItem(1, "approved");
    server.use(
      http.get("*/api/browser", () =>
        HttpResponse.json(
          browserOf({
            ...FILL_ACTIVE,
            purpose: "apply_submit",
            application_id: item.id,
          }),
        ),
      ),
    );
    fakeQueue([item]);
    const views = await watchTheBrowser();
    const { screen: drawn } = await connected(opened);
    const view = within(views).getByRole("region", {
      name: live("Robotics Engineer 1"),
    });
    expect(await within(view).findByRole("status")).toHaveTextContent(
      "The assistant fills the form again with your approved answers, then submits it.",
    );
    expect(drawn.viewOnly).toBe(true);
    expect(
      within(view).queryByRole("button", { name: "Use the browser myself" }),
    ).toBeNull();
  });

  it.each([
    [
      "host_pace",
      "Waiting for its turn. The app spaces out submissions to the same site, so this one waits a little.",
    ],
    [
      "browser_queue",
      "Waiting for the browser, which is busy with another task. The live view shows here once it is free.",
    ],
    [null, "Your browser starts soon."],
  ])(
    "says what an approved form without its lease waits for (%s)",
    async (needs, sentence) => {
      const opened = fakeScreens();
      fakeQueue([queueItem(1, "approved", { needs })]);
      const views = await watchTheBrowser();
      const view = within(views).getByRole("region", {
        name: live("Robotics Engineer 1"),
      });
      await waitFor(() => {
        expect(view).toHaveTextContent(sentence);
      });
      expect(view.textContent.includes("spaces out")).toBe(
        needs === "host_pace",
      );
      expect(opened).toHaveLength(0);
    },
  );

  it.each([
    ["Apply myself", queueItem(1, "filling", { mode: "manual" })],
    ["an application by e-mail", queueItem(1, "filling", { ats: "email" })],
    ["one in its hold", queueItem(1, "held", { mode: "full_auto" })],
    ["one waiting for its documents", queueItem(1, "queued")],
  ])("shows none for %s", async (_, item) => {
    const opened = fakeScreens();
    fakeQueue([item]);
    renderApp(PATH);
    await screen.findByRole("article", { name: /Robotics Engineer 1/ });
    expect(
      screen.queryByRole("button", { name: "Watch the browser" }),
    ).toBeNull();
    expect(opened).toHaveLength(0);
  });
});

describe("the three groups of the page", () => {
  /** The person's newest applications as `GET /api/applications` answers, and their postings. */
  function fakeRecent(items: ReturnType<typeof queueItem>[], fail = false) {
    server.use(
      http.get("*/api/applications", () =>
        fail
          ? HttpResponse.json({ detail: "Try again later." }, { status: 503 })
          : HttpResponse.json({ items }),
      ),
      http.get("*/api/jobs/:id", ({ params }) => {
        const found = items.find((one) => one.posting_id === params.id);
        // Any other address (the searches, the sweeps) goes on to its own handler.
        if (!found) return undefined;
        return HttpResponse.json(
          makeDetail({
            id: found.posting_id,
            title: found.title,
            company: found.company,
          }),
        );
      }),
    );
  }

  it("counts each group, and lists what ended last with its end and what happened", async () => {
    const waiting = queueItem(1, "ready");
    const going = queueItem(2, "queued", { needs: "browser_line", place: 1 });
    fakeQueue([waiting, going]);
    const sent = queueItem(3, "submitted", {
      title: "Data engineer",
      submitted_at: "2026-10-16T09:00:00Z",
    });
    const cancelled = queueItem(4, "cancelled", {
      title: "Platform engineer",
      error_code: "cancelled_by_person",
    });
    fakeRecent([waiting, going, sent, cancelled]);
    renderApp(PATH);

    const ended = await screen.findByRole("region", { name: "Ended (2)" });
    expect(section(/^Waiting for you \(1\)$/)).toBeInTheDocument();
    expect(section(/^Under way \(1\)$/)).toBeInTheDocument();
    const figures = [
      ...document.querySelectorAll("[data-slot=key-figure]"),
    ].map((figure) => figure.textContent);
    expect(figures).toEqual(["Waiting for you1", "Under way1", "Ended2"]);

    const rows = within(
      within(ended).getByRole("list", { name: "Ended applications" }),
    ).getAllByRole("listitem");
    expect(rows).toHaveLength(2);
    const [first, second] = rows as [HTMLElement, HTMLElement];
    await within(first).findByRole("link", { name: "Data engineer" });
    expect(first).toHaveTextContent("Applied. The form was submitted.");
    expect(first).toHaveTextContent("Sent");
    expect(first).toHaveTextContent("16 Oct 2026");
    expect(
      within(first).getByRole("link", { name: "Data engineer" }),
    ).toHaveAttribute("href", `/jobs/${sent.posting_id}`);
    await within(second).findByRole("link", { name: "Platform engineer" });
    expect(second).toHaveTextContent("Cancelled by you. Nothing was sent.");
    // Ended rows are no cards: the queue's articles stay the two live ones.
    expect(screen.getAllByRole("article")).toHaveLength(2);
    // The live groups come before Ended.
    const regions = screen
      .getAllByRole("region")
      .map((one) => one.getAttribute("aria-labelledby"))
      .map((id) => document.getElementById(id ?? "")?.textContent ?? "");
    expect(
      regions.findIndex((name) => name.startsWith("Ended")),
    ).toBeGreaterThan(
      regions.findIndex((name) => name.startsWith("Under way")),
    );
    expect(document.body.textContent).not.toMatch(SEPARATOR);
  });

  it("shows the stage of each card beside its title", async () => {
    fakeQueue([
      queueItem(1, "submit_unknown"),
      queueItem(2, "queued", { needs: "browser_line", place: 3 }),
    ]);
    renderApp(PATH);
    const unknown = await screen.findByRole("article", {
      name: /Robotics Engineer 1/,
    });
    expect(unknown).toHaveTextContent("May have been sent");
    expect(card("Robotics Engineer 2")).toHaveTextContent("Place 3 in line");
  });

  it("puts the card's primary action first, Cancel after it", async () => {
    fakeQueue([queueItem(1, "needs_person", { needs: "agent_asked" })]);
    renderApp(PATH);
    const asked = await screen.findByRole("article", {
      name: /Robotics Engineer 1/,
    });
    await within(asked).findByRole("button", { name: "Try again" });
    const names = within(asked)
      .getAllByRole("button")
      .map((one) => one.textContent);
    expect(names.indexOf("Cancel application")).toBeGreaterThan(
      names.indexOf("Try again"),
    );
    expect(names.indexOf("Try again")).toBeGreaterThanOrEqual(0);
  });

  it("shows ten ended applications, then ten more on a click", async () => {
    fakeQueue([]);
    const ended = Array.from({ length: 12 }, (_, n) =>
      queueItem(n + 1, "submitted"),
    );
    fakeRecent(ended);
    const user = userEvent.setup();
    renderApp(PATH);
    const region = await screen.findByRole("region", { name: "Ended (12)" });
    // The empty queue still says so, above what ended.
    expect(screen.getByText(/Your queue is empty/)).toBeInTheDocument();
    expect(within(region).getAllByRole("listitem")).toHaveLength(10);
    await user.click(
      within(region).getByRole("button", { name: "Show 2 more" }),
    );
    expect(within(region).getAllByRole("listitem")).toHaveLength(12);
    expect(within(region).queryByRole("button", { name: /Show/ })).toBeNull();
  });

  it("says when the ended applications could not be read, with Retry, and keeps the queue", async () => {
    fakeQueue([queueItem(1, "ready")]);
    fakeRecent([], true);
    renderApp(PATH);
    await screen.findByRole("article", { name: /Robotics Engineer 1/ });
    const region = await screen.findByRole(
      "region",
      { name: "Ended" },
      { timeout: 5000 },
    );
    expect(region).toHaveTextContent(
      "Your ended applications could not be loaded.",
    );
    within(region).getByRole("button", { name: "Retry" });
    expect(screen.getByText("Not read yet")).toBeInTheDocument();
  });

  it("leads to the application settings", async () => {
    fakeQueue([]);
    renderApp(PATH);
    expect(
      await screen.findByRole("link", { name: "Application settings" }),
    ).toHaveAttribute("href", "/settings/applications");
  });
});
