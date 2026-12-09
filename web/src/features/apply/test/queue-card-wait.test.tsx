import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import {
  chatWith,
  CODE_ASK,
  SIGNIN_ASK,
  WAIT_NOW,
} from "@/design-system/fixtures/agent-wait";
import { SAID } from "@/test/agent-wait";
import { fakeQueue, queueItem } from "@/test/apply-queue";
import { fakeSession, member } from "@/test/auth";
import { renderApp } from "@/test/render";

import { ASK_NOT_SHOWN, CODE_BY_HAND } from "../helpers/agent-wait";
import { DECISIONS } from "../helpers/decisions";

beforeEach(() => {
  fakeSession(member);
});

async function card(title: RegExp) {
  return within(await screen.findByRole("article", { name: title }));
}

describe("the apply agent's wait on the Applications page (A25)", () => {
  it("shows the assistant's sentence, the box and the browser on the card, among those waiting for you, even after a send button", async () => {
    const asking = queueItem(1, "needs_person", {
      title: "Robot Arm Engineer",
      mode: "direct",
      needs: "agent_waits",
    });
    const afterSend = queueItem(2, "submitting", {
      title: "Drone Pilot",
      mode: "direct",
      needs: "agent_waits",
    });
    const fake = fakeQueue([asking, afterSend]);
    fake.now = WAIT_NOW;
    fake.details[asking.id] = {
      question: SIGNIN_ASK,
      chat: chatWith(SIGNIN_ASK),
    };
    fake.details[afterSend.id] = {
      question: { ...CODE_ASK, after_send: true },
      chat: chatWith(CODE_ASK),
    };
    renderApp("/applications");
    const first = await card(/Robot Arm Engineer/);
    expect(await first.findByText(SIGNIN_ASK.sentence)).toBeInTheDocument();
    expect(
      first.getByLabelText("Your answer to the assistant"),
    ).toBeInTheDocument();
    expect(
      first.getByRole("button", { name: "Watch the browser" }),
    ).toBeInTheDocument();
    expect(first.queryByRole("button", { name: "Reject" })).toBeNull();
    expect(
      first.getByRole("button", { name: "Cancel application" }),
    ).toBeInTheDocument();

    const second = await card(/Drone Pilot/);
    expect(
      await second.findByLabelText("The code the site sent you"),
    ).toBeInTheDocument();
    expect(second.getByText(CODE_BY_HAND)).toBeInTheDocument();
    // Both wait for the person: the api lists them first, and so does the page.
    const waiting = screen
      .getByRole("heading", { name: "Waiting for you (2)" })
      .closest("section") as HTMLElement;
    expect(
      within(waiting).getByRole("article", { name: /Drone Pilot/ }),
    ).toBeInTheDocument();
  });

  it("says so on the card when the run waits and the detail carries no ask, with Cancel", async () => {
    const asking = queueItem(1, "needs_person", {
      title: "Robot Arm Engineer",
      mode: "direct",
      needs: "agent_waits",
    });
    const fake = fakeQueue([asking]);
    fake.now = WAIT_NOW;
    fake.details[asking.id] = { question: null, chat: [] };
    renderApp("/applications");
    const one = await card(/Robot Arm Engineer/);
    expect(await one.findByText(ASK_NOT_SHOWN)).toBeInTheDocument();
    expect(
      one.getByRole("button", { name: "Cancel application" }),
    ).toBeInTheDocument();
  });

  it.each([
    ["person_late", false, "Resume", DECISIONS.resumeAsked],
    ["person_late", true, "Resume", DECISIONS.resumeAskedAfterSend],
    ["run_ended", false, "Try again", DECISIONS.retryAsked],
  ])(
    "offers a retry and Cancel once the wait ended (%s, after a send %s), Resume only when nobody came to a sign in",
    async (end, afterSend, label, dialogWords) => {
      const user = userEvent.setup();
      const asked = queueItem(1, "needs_person", {
        title: "Robot Arm Engineer",
        mode: "direct",
        needs: "agent_asked",
      });
      const fake = fakeQueue([asked]);
      fake.details[asked.id] = {
        question: { ...SIGNIN_ASK, live: false, after_send: afterSend },
        chat: chatWith(SIGNIN_ASK, end),
      };
      renderApp("/applications");
      const one = await card(/Robot Arm Engineer/);
      await one.findByText(SIGNIN_ASK.sentence);
      expect(one.queryByLabelText("Your answer to the assistant")).toBeNull();
      expect(one.queryByRole("button", { name: "Reject" })).toBeNull();
      const names = one
        .getAllByRole("button")
        .map((button) => button.textContent);
      expect(names).toContain(label);
      expect(names.includes("Resume")).toBe(label === "Resume");
      if (label === "Resume") {
        const line = one.getByText(/asked you to sign in/);
        expect(line).toHaveTextContent(
          /^The site careers\.example\.org asked you to sign in and nobody was there in time\./,
        );
        expect(line.textContent.includes("may already have gone")).toBe(
          afterSend,
        );
        expect(names.indexOf("Resume")).toBeLessThan(
          names.indexOf("Cancel application"),
        );
        expect(names).not.toContain("Try again");
      }
      await user.click(one.getByRole("button", { name: label }));
      const dialog = await screen.findByRole("alertdialog");
      expect(dialog).toHaveTextContent(dialogWords.sentence);
      await user.click(within(dialog).getByRole("button", { name: label }));
      await waitFor(() => {
        expect(fake.decisions).toEqual([{ id: asked.id, action: "retry" }]);
      });
    },
  );

  it("gives a code from the card, the box emptied at once, and shows the api's line of it", async () => {
    const user = userEvent.setup();
    const asking = queueItem(1, "needs_person", {
      title: "Robot Arm Engineer",
      mode: "direct",
      needs: "agent_waits",
    });
    const fake = fakeQueue([asking]);
    fake.now = WAIT_NOW;
    fake.details[asking.id] = { question: CODE_ASK, chat: chatWith(CODE_ASK) };
    renderApp("/applications");
    const one = await card(/Robot Arm Engineer/);
    const box = await one.findByLabelText("The code the site sent you");
    await user.type(box, "K7Q 2X9");
    await user.click(one.getByRole("button", { name: "Give the code" }));
    expect(box).toHaveValue("");
    expect(await one.findByText(SAID.codeSaid)).toBeInTheDocument();
    expect(fake.agent.sent).toEqual([
      { route: "question", body: { code: "K7Q 2X9" } },
    ]);
  });

  it("writes to the assistant from the card of a fill under way, and says whether it read it", async () => {
    const user = userEvent.setup();
    const working = queueItem(1, "filling", {
      title: "Robot Arm Engineer",
      mode: "direct",
    });
    const fake = fakeQueue([working]);
    fake.details[working.id] = { chat: [] };
    renderApp("/applications");
    const one = await card(/Robot Arm Engineer/);
    await user.type(
      await one.findByLabelText("Write to the assistant"),
      "Use the cover letter as it is.",
    );
    await user.click(one.getByRole("button", { name: "Send the message" }));
    expect(
      await one.findByText(
        "You, to the assistant. The assistant has not read it yet.",
      ),
    ).toBeInTheDocument();
    expect(fake.agent.sent).toEqual([
      { route: "messages", body: { text: "Use the cover letter as it is." } },
    ]);
  });

  it("says on the card that the run stopped because a page showed the code again", async () => {
    fakeQueue([
      queueItem(1, "submit_unknown", {
        title: "Robot Arm Engineer",
        mode: "direct",
        error_code: "code_shown",
      }),
    ]);
    renderApp("/applications");
    const one = await card(/Robot Arm Engineer/);
    expect(
      await one.findByText(
        "The code you gave showed again, so the assistant stopped, and the site may already have the application. Look for a confirmation mail or on the site.",
      ),
    ).toBeInTheDocument();
  });
});

describe("what a queued application waits for on the Applications page (A26)", () => {
  it("shows each card's wait and place in line as the api says them", async () => {
    fakeQueue([
      queueItem(1, "queued", {
        title: "Robot Arm Engineer",
        mode: "direct",
        needs: "documents:writing",
      }),
      queueItem(2, "queued", {
        title: "Drone Pilot",
        needs: "browser_line",
        place: 3,
      }),
      queueItem(3, "queued", {
        title: "Warehouse Planner",
        needs: "browser_yours",
        place: 2,
      }),
    ]);
    renderApp("/applications");
    expect(
      await (
        await card(/Robot Arm Engineer/)
      ).findByText(
        "Writing your CV and letter, then sending. The form is filled and sent once they are ready.",
      ),
    ).toBeInTheDocument();
    expect(
      (await card(/Drone Pilot/)).getByText(
        "Your documents are ready. Waiting for the browser: 2 of your applications go first.",
      ),
    ).toBeInTheDocument();
    expect(
      (await card(/Warehouse Planner/)).getByText(
        "Your documents are ready. The browser is with another of your applications, which waits for you: this one goes on after it.",
      ),
    ).toBeInTheDocument();
  });
});
