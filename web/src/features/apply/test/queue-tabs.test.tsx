import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeQueue, queueItem } from "@/test/apply-queue";
import { fakeSession, member } from "@/test/auth";
import { renderApp } from "@/test/render";

import { queueKey } from "../api/queue-api";

const PATH = "/applications";

/** A group's tab, whose name is its label and, once the queue is read, its count. */
const tab = (name: string) =>
  screen.getByRole("tab", { name: new RegExp(`^${name}`) });
/** The tab panel of a group, which holds it whether it is open or not. */
const panelOf = (name: string) =>
  document.getElementById(tab(name).getAttribute("aria-controls") ?? "");

describe("the groups of Applications, one tab each", () => {
  it("opens Waiting for you when something waits, and keeps the tab the person picks", async () => {
    fakeSession(member);
    fakeQueue([
      queueItem(1, "ready", { shot_id: "shot-1", left: 0, required_left: 0 }),
      queueItem(2, "queued", { needs: "browser_line", place: 1 }),
    ]);
    const user = userEvent.setup();
    renderApp(PATH);

    await screen.findByRole("region", { name: "Waiting for you (1)" });
    expect(
      within(screen.getByRole("tablist", { name: "Groups of applications" }))
        .getAllByRole("tab")
        .map((one) => one.textContent),
    ).toEqual([
      expect.stringMatching(/^Waiting for you/),
      expect.stringMatching(/^Under way/),
      expect.stringMatching(/^Ended/),
      "Follow ups",
    ]);
    // The page no longer opens a tab by itself as the queue moves: each tab says how many it holds.
    expect(tab("Waiting for you")).toHaveAccessibleName(
      "Waiting for you, 1 waiting",
    );
    expect(tab("Under way")).toHaveAccessibleName("Under way (1)");
    expect(tab("Waiting for you")).toHaveAttribute("aria-selected", "true");
    expect(panelOf("Waiting for you")).toHaveAttribute("data-state", "active");
    // Every group stays mounted, so a draft typed in a card survives a switch.
    expect(panelOf("Under way")).toHaveAttribute("data-state", "inactive");
    expect(
      within(panelOf("Under way")!).getByRole("region", {
        name: "Under way (1)",
      }),
    ).toBeInTheDocument();

    await user.click(tab("Under way"));
    expect(tab("Under way")).toHaveAttribute("aria-selected", "true");
    expect(panelOf("Waiting for you")).toHaveAttribute(
      "data-state",
      "inactive",
    );
  });

  it("opens Under way when nothing waits", async () => {
    fakeSession(member);
    fakeQueue([queueItem(2, "queued", { needs: "browser_line", place: 1 })]);
    renderApp(PATH);

    await screen.findByRole("region", { name: "Under way (1)" });
    expect(tab("Under way")).toHaveAttribute("aria-selected", "true");
  });

  it("opens Waiting for you with the empty queue's way to Jobs when there is no application", async () => {
    fakeSession(member);
    fakeQueue([]);
    renderApp(PATH);

    await screen.findByText("Your queue is empty");
    expect(tab("Waiting for you")).toHaveAttribute("aria-selected", "true");
    expect(
      within(panelOf("Waiting for you")!).getByRole("link", {
        name: "Open Jobs",
      }),
    ).toBeInTheDocument();
    expect(panelOf("Under way")).toHaveTextContent("Nothing is under way.");
  });

  it("keeps Under way open when an application starts to wait", async () => {
    fakeSession(member);
    const api = fakeQueue([
      queueItem(2, "queued", { needs: "browser_line", place: 1 }),
    ]);
    const { client } = renderApp(PATH);
    await screen.findByRole("region", { name: "Under way (1)" });
    expect(tab("Under way")).toHaveAttribute("aria-selected", "true");

    api.items = [queueItem(1, "ready"), ...api.items];
    await client.invalidateQueries({ queryKey: queueKey });

    await screen.findByRole("region", { name: "Waiting for you (1)" });
    expect(tab("Under way")).toHaveAttribute("aria-selected", "true");
    expect(panelOf("Waiting for you")).toHaveAttribute(
      "data-state",
      "inactive",
    );
  });

  it("keeps Waiting for you and the focus on the results when Approve all approves every form", async () => {
    fakeSession(member);
    const api = fakeQueue([queueItem(1, "ready"), queueItem(2, "ready")]);
    const user = userEvent.setup();
    const { client } = renderApp(PATH);
    await user.click(
      await screen.findByRole("button", { name: "Approve all ready (2)" }),
    );
    const dialog = await screen.findByRole("alertdialog");
    await user.click(
      within(dialog).getByRole("button", { name: "Approve and submit all" }),
    );

    const status = (await screen.findByText("2 forms approved.")).closest(
      "[role=status]",
    );
    // Both are under way now: Waiting for you is empty and stays open.
    const waiting = await screen.findByRole("region", {
      name: "Waiting for you (0)",
    });
    expect(tab("Waiting for you")).toHaveAttribute("aria-selected", "true");
    expect(panelOf("Waiting for you")).toContainElement(status as HTMLElement);
    // The results flow before the section, never in its heading row that stays in view.
    expect(waiting).not.toContainElement(status as HTMLElement);
    await waitFor(() => {
      expect(status).toHaveFocus();
    });

    // Sent and gone: the queue is empty, and the results keep the focus.
    api.items = [];
    await client.invalidateQueries({ queryKey: queueKey });
    await screen.findByText("Your queue is empty");
    expect(status).toHaveFocus();
  });
});
