import { screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";

import { fakeQueue, queueItem } from "@/test/apply-queue";
import { fakeSession, member } from "@/test/auth";
import { renderApp } from "@/test/render";

beforeEach(() => {
  fakeSession(member);
});

const LIST = "Your other applications to this company";

describe("a card of Applications says the person's other applications to the same company (A28)", () => {
  it("names the other one on each card, as the api says it, and keeps the card's own actions", async () => {
    fakeQueue([
      queueItem(1, "queued", {
        company: "Example Robotics",
        title: "Robotics Engineer",
        mode: "direct",
        same_company: [
          "You also apply to Example Robotics SA with Ingénieur Robotique.",
        ],
      }),
      queueItem(2, "queued", {
        company: "Example Robotics SA",
        title: "Ingénieur Robotique",
        mode: "direct",
        same_company: [
          "You also apply to Example Robotics with Robotics Engineer.",
        ],
      }),
    ]);
    renderApp("/applications");
    const second = await screen.findByRole("article", {
      name: /Ingénieur Robotique/,
    });
    const said = within(second).getByRole("list", { name: LIST });
    expect(within(said).getByRole("listitem")).toHaveTextContent(
      "You also apply to Example Robotics with Robotics Engineer.",
    );
    const first = screen.getByRole("article", { name: /Robotics Engineer/ });
    expect(within(first).getByRole("list", { name: LIST })).toHaveTextContent(
      "You also apply to Example Robotics SA with Ingénieur Robotique.",
    );
    // A sentence, never a stop: the card offers what it offers without it.
    expect(
      within(second).getByRole("button", { name: /Cancel/ }),
    ).toBeEnabled();
  });

  it("says nothing when the api names no other application", async () => {
    fakeQueue([queueItem(1, "queued", { title: "Robot Arm Engineer" })]);
    renderApp("/applications");
    const card = await screen.findByRole("article", {
      name: /Robot Arm Engineer/,
    });
    expect(within(card).queryByRole("list", { name: LIST })).toBeNull();
  });
});
