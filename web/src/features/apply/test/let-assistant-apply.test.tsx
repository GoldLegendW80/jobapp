import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it } from "vitest";

import { NeedsPerson } from "@/components/shared/apply/needs-person";
import { answerWord, stateWords } from "@/features/overview/helpers/overview";
import { APP_ID, fakeApplication } from "@/test/apply";
import { fakeQueue, queueItem } from "@/test/apply-queue";
import { fakeSession, member } from "@/test/auth";
import { makeDetail } from "@/test/jobs";
import { renderApp, renderWithQuery } from "@/test/render";
import { server } from "@/test/server";

const DASHES = /[–—]| - /;
const NO_SUBMIT = { needs: "submit_not_designated" };

/** The api's answer to Let the assistant apply: queued once, a 409 in its own words after. */
function fakeHandOver() {
  const posts: string[] = [];
  server.use(
    http.post("*/api/applications/:id/assistant", ({ params }) => {
      posts.push(String(params.id));
      if (posts.length > 1) {
        return HttpResponse.json(
          {
            detail:
              "Only an application whose form the assistant could not fill at all can be handed to it.",
            code: "not_for_assistant",
          },
          { status: 409 },
        );
      }
      return HttpResponse.json(
        fakeApplication("queued", { id: String(params.id) }),
      );
    }),
  );
  return posts;
}

beforeEach(() => {
  fakeSession(member);
});

describe("Let the assistant apply on the Applications page (A37)", () => {
  it("is the card's first button when the api offers it, and hands the item over once", async () => {
    const posts = fakeHandOver();
    const item = queueItem(1, "needs_person", {
      ...NO_SUBMIT,
      ats: "vie",
      title: "Robotics Engineer VIE",
      assistant_apply: true,
    });
    fakeQueue([item]);
    renderApp("/applications");
    const card = await screen.findByRole("article", {
      name: /Robotics Engineer VIE/,
    });
    const names = within(card)
      .getAllByRole("button")
      .map((button) => button.textContent);
    const offer = names.indexOf("Let the assistant apply");
    expect(offer).toBeGreaterThanOrEqual(0);
    expect(offer).toBeLessThan(names.indexOf("Reject"));
    expect(offer).toBeLessThan(names.indexOf("Cancel application"));
    expect(card.textContent).not.toMatch(DASHES);
    await userEvent.click(
      within(card).getByRole("button", { name: "Let the assistant apply" }),
    );
    await waitFor(() => {
      expect(posts).toEqual([item.id]);
    });
  });

  it("is not offered when the api does not offer it", async () => {
    fakeQueue([
      queueItem(2, "needs_person", { ...NO_SUBMIT, title: "Filled Engineer" }),
    ]);
    renderApp("/applications");
    const card = await screen.findByRole("article", {
      name: /Filled Engineer/,
    });
    expect(
      within(card).queryByRole("button", { name: "Let the assistant apply" }),
    ).toBeNull();
  });
});

describe("Let the assistant apply on the posting page (A37)", () => {
  function detailSays(offered: boolean) {
    server.use(
      http.get("*/api/applications/:id", () =>
        HttpResponse.json({
          ...fakeApplication("needs_person", NO_SUBMIT),
          events: [],
          assistant_apply: offered,
        }),
      ),
    );
  }

  it("offers it under what the form needs, then shows a refusal in the api's words", async () => {
    detailSays(true);
    const posts = fakeHandOver();
    renderWithQuery(
      <NeedsPerson
        application={fakeApplication("needs_person", NO_SUBMIT)}
        job={makeDetail()}
      />,
    );
    const button = await screen.findByRole("button", {
      name: "Let the assistant apply",
    });
    expect(
      screen.getByText(/If the site asks you to sign in, it waits for you/),
    ).toBeInTheDocument();
    await userEvent.click(button);
    await waitFor(() => {
      expect(posts).toEqual([APP_ID]);
    });
    await userEvent.click(button);
    expect(
      await screen.findByText(
        "Only an application whose form the assistant could not fill at all can be handed to it.",
      ),
    ).toHaveAttribute("role", "alert");
    expect(screen.getByTestId("needs-person").textContent).not.toMatch(DASHES);
  });

  it("offers nothing when the api says no", async () => {
    detailSays(false);
    renderWithQuery(
      <NeedsPerson
        application={fakeApplication("needs_person", NO_SUBMIT)}
        job={makeDetail()}
      />,
    );
    await screen.findByTestId("needs-person");
    await waitFor(() => {
      expect(
        screen.queryByRole("button", { name: "Let the assistant apply" }),
      ).toBeNull();
    });
  });

  it("offers Sign in, not the assistant, for a signed out offer page", () => {
    renderWithQuery(
      <NeedsPerson
        application={fakeApplication("needs_person", {
          needs: "signin",
          ats: "vie",
          form_url: "https://vie.example.org/offres/990001",
        })}
        job={makeDetail()}
      />,
    );
    expect(
      screen.getByText("Needs you: sign in to vie.example.org"),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Let the assistant apply" }),
    ).toBeNull();
  });
});

describe("What needs you on the Overview (A37)", () => {
  it("says Sign in for a signed out offer and Let the assistant apply for a form it could not fill", () => {
    const signIn = queueItem(1, "needs_person", { needs: "signin" });
    const offered = queueItem(2, "needs_person", {
      ...NO_SUBMIT,
      assistant_apply: true,
    });
    const notOffered = queueItem(3, "needs_person", NO_SUBMIT);
    expect(answerWord(signIn)).toBe("Sign in");
    expect(stateWords(signIn).label).toBe("Sign in");
    expect(answerWord(offered)).toBe("Let the assistant apply");
    expect(answerWord(notOffered)).toBe("Answer");
  });
});
