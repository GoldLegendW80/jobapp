import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import {
  chatWith,
  CODE_ASK,
  SIGNIN_ASK,
} from "@/design-system/fixtures/agent-wait";
import { fakeQueue, queueItem } from "@/test/apply-queue";
import { fakeSession, member } from "@/test/auth";
import { renderApp } from "@/test/render";

import { DECISIONS } from "../helpers/decisions";
import { STILL_ASKS } from "../helpers/send-case";

beforeEach(() => {
  fakeSession(member);
});

async function card(title: RegExp) {
  return within(await screen.findByRole("article", { name: title }));
}

const DECIDE = [
  "It was not sent, try again",
  "It was sent",
  "It was not sent",
  "It was not sent, stop here",
  "Try again",
  "Resume",
];
const decisions = (found: Awaited<ReturnType<typeof card>>) =>
  found
    .getAllByRole("button")
    .map((button) => button.textContent)
    .filter((name) => DECIDE.includes(name));

describe("a send the app could not confirm, on the Applications page (A30)", () => {
  it("says what the assistant saw and offers the one click first when it reported that it sent nothing", async () => {
    const said = queueItem(1, "submit_unknown", {
      title: "Robot Arm Engineer",
      mode: "direct",
      error_code: "no_confirmation",
      send_case: "said_not_sent",
      send_case_arm: 41,
    });
    const fake = fakeQueue([said]);
    fake.details[said.id] = {
      summary: "The posting leads to a partner page with no form. I stopped.",
    };
    renderApp("/applications");
    const found = await card(/Robot Arm Engineer/);
    expect(
      await found.findByText(
        "The assistant says it clicked no send button and sent nothing: “The posting leads to a partner page with no form.”",
      ),
    ).toBeInTheDocument();
    expect(found.getByText(STILL_ASKS)).toBeInTheDocument();
    expect(decisions(found)).toEqual([
      "It was not sent, try again",
      "It was sent",
      "It was not sent, stop here",
    ]);
    await userEvent.click(
      found.getByRole("button", { name: "It was not sent, try again" }),
    );
    await waitFor(() => {
      expect(fake.decisions).toEqual([
        { id: said.id, action: "not-sent-retry", arm: 41 },
      ]);
    });
    // One click: no dialog asks first.
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });

  it("names the wait at an account page, and keeps both actions alike for every other case", async () => {
    fakeQueue([
      queueItem(1, "submit_unknown", {
        title: "Drone Pilot",
        mode: "direct",
        error_code: "person_late",
        send_case: "waited_at_wall",
        send_case_arm: 27,
      }),
      queueItem(2, "submit_unknown", {
        title: "Line Cook",
        mode: "direct",
        error_code: "send_clicked",
        send_case: "may_have_sent",
        send_case_arm: 12,
      }),
      queueItem(3, "submit_unknown", {
        title: "Night Porter",
        mode: "direct",
        error_code: "interrupted",
      }),
      // A case with no run named: nothing for the one click to send back.
      queueItem(4, "submit_unknown", {
        title: "Sous Chef",
        mode: "direct",
        error_code: "no_confirmation",
        send_case: "said_not_sent",
      }),
    ]);
    renderApp("/applications");
    const wall = await card(/Drone Pilot/);
    expect(
      await wall.findByText(
        "The assistant stopped at the site's sign in or account page to wait for you, and nobody came in time.",
      ),
    ).toBeInTheDocument();
    // A36: nothing was filled, so nothing was sent: the one click reads Resume.
    expect(decisions(wall)).toEqual([
      "Resume",
      "It was sent",
      "It was not sent, stop here",
    ]);
    for (const title of [/Line Cook/, /Night Porter/, /Sous Chef/]) {
      const other = await card(title);
      expect(other.queryByText(STILL_ASKS)).toBeNull();
      expect(decisions(other)).toEqual([
        "It was sent",
        "It was not sent",
        "Try again",
      ]);
    }
  });

  it("names the site and puts Resume first when nobody came to a sign in after a send button (A36)", async () => {
    const user = userEvent.setup();
    const late = queueItem(1, "submit_unknown", {
      title: "Robot Arm Engineer",
      mode: "direct",
      error_code: "person_late",
      send_case: "may_have_sent",
      send_case_arm: 27,
    });
    const fake = fakeQueue([late]);
    fake.details[late.id] = {
      agent: true,
      question: { ...SIGNIN_ASK, live: false, after_send: true },
      chat: chatWith(SIGNIN_ASK, "person_late"),
    };
    renderApp("/applications");
    const found = await card(/Robot Arm Engineer/);
    const line = await found.findByText(
      /careers\.example\.org asked you to sign in/,
    );
    expect(line).toHaveTextContent(
      "The site careers.example.org asked you to sign in and nobody was there in time. A send button was clicked before, so the form may already have gone. Resume opens the site again and waits for you.",
    );
    expect(line.textContent).not.toMatch(/[–—]| - /);
    expect(decisions(found)).toEqual([
      "Resume",
      "It was sent",
      "It was not sent",
    ]);
    await user.click(found.getByRole("button", { name: "Resume" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent(DECISIONS.retryAgent.sentence);
    await user.click(
      within(dialog).getByRole("button", { name: "Apply again" }),
    );
    await waitFor(() => {
      expect(fake.decisions).toEqual([{ id: late.id, action: "retry" }]);
    });
  });

  it("keeps Try again when the ask was for a code, not a sign in (A36)", async () => {
    const late = queueItem(1, "submit_unknown", {
      title: "Robot Arm Engineer",
      mode: "direct",
      error_code: "person_late",
      send_case: "may_have_sent",
    });
    const fake = fakeQueue([late]);
    fake.details[late.id] = {
      question: { ...CODE_ASK, live: false, after_send: true },
      chat: chatWith(CODE_ASK, "person_late"),
    };
    renderApp("/applications");
    const found = await card(/Robot Arm Engineer/);
    await found.findByText(/Nobody answered the assistant in time/);
    expect(decisions(found)).toEqual([
      "It was sent",
      "It was not sent",
      "Try again",
    ]);
  });

  it("says the api's sentence when another run ended since the card was read, and keeps the card", async () => {
    const said = queueItem(1, "submit_unknown", {
      title: "Robot Arm Engineer",
      mode: "direct",
      error_code: "no_confirmation",
      send_case: "said_not_sent",
      send_case_arm: 41,
    });
    const fake = fakeQueue([said]);
    fake.next = {
      detail:
        "The assistant's report on this application changed. Check what it says now, then choose.",
      code: "case_changed",
    };
    renderApp("/applications");
    const found = await card(/Robot Arm Engineer/);
    await userEvent.click(
      await found.findByRole("button", { name: "It was not sent, try again" }),
    );
    expect(
      await found.findByText(
        "The assistant's report on this application changed. Check what it says now, then choose.",
      ),
    ).toBeInTheDocument();
    expect(fake.decisions).toEqual([
      { id: said.id, action: "not-sent-retry", arm: 41 },
    ]);
    expect(found.getByRole("button", { name: "It was sent" })).toBeEnabled();
  });
});
