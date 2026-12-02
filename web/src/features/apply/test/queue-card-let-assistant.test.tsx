import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { fakeQueue, queueItem } from "@/test/apply-queue";
import { fakeSession, member } from "@/test/auth";
import { renderApp } from "@/test/render";

beforeEach(() => {
  fakeSession(member);
});

const LET = "Let the assistant apply";

describe("Let the assistant apply, on the Applications page (A37)", () => {
  it("is offered on the card the api names, with what it does, and one click hands it over", async () => {
    const stuck = queueItem(1, "needs_person", {
      title: "VIE Robotics Engineer",
      mode: "review",
      needs: "submit_not_designated",
      offers_assistant: true,
    });
    const other = queueItem(2, "needs_person", {
      title: "Line Cook",
      mode: "review",
      needs: "submit_not_designated",
    });
    const fake = fakeQueue([stuck, other]);
    renderApp("/applications");
    const found = within(
      await screen.findByRole("article", { name: /VIE Robotics Engineer/ }),
    );
    const button = await found.findByRole("button", { name: LET });
    expect(button).toHaveAccessibleDescription(/nothing is sent before you do/);
    const quiet = within(screen.getByRole("article", { name: /Line Cook/ }));
    expect(quiet.queryByRole("button", { name: LET })).not.toBeInTheDocument();
    await userEvent.click(button);
    await waitFor(() => {
      expect(fake.decisions).toEqual([{ id: stuck.id, action: "assistant" }]);
    });
    // No dialog asks first, and the card no longer offers it once the api says so.
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    await waitFor(() => {
      expect(screen.queryAllByRole("button", { name: LET })).toHaveLength(0);
    });
  });
});
