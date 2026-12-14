import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeSession, member } from "@/test/auth";
import { fakeProfile } from "@/test/profile";
import { renderApp } from "@/test/render";

// Settings, Search (owner, 2026-11-05: "search setting should be in the settings of the user").
describe("Settings, Search", () => {
  it("holds the Search tab with its save under the Settings heading, beside Applying and Account", async () => {
    fakeSession(member);
    fakeProfile();
    const user = userEvent.setup();
    const { location } = renderApp("/settings/search");
    expect(
      await screen.findByRole("heading", { level: 1, name: "Settings" }),
    ).toBeVisible();
    expect(document.title).toBe("Search settings · jobapp");
    const form = await screen.findByRole("form", { name: "Search" });
    expect(within(form).getByText("Job titles")).toBeVisible();
    expect(
      within(form).getByRole("button", { name: "Save search" }),
    ).toBeVisible();
    const tabs = screen.getByRole("tablist", { name: "Settings" });
    expect(
      within(tabs)
        .getAllByRole("tab")
        .map((tab) => tab.textContent),
    ).toEqual(["Search", "Applying", "Account"]);
    expect(within(tabs).getByRole("tab", { name: "Search" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    await user.click(within(tabs).getByRole("tab", { name: "Applying" }));
    await waitFor(() => {
      expect(location()).toBe("/settings/applications");
    });
    expect(
      await screen.findByRole("heading", { name: "When you click Apply" }),
    ).toBeVisible();
    expect(
      screen.getByRole("heading", { level: 1, name: "Settings" }),
    ).toBeVisible();
    expect(document.title).toBe("Application settings · jobapp");
  });

  it("is what the user menu's Settings opens first", async () => {
    fakeSession(member);
    fakeProfile();
    const user = userEvent.setup();
    const { location } = renderApp("/profile?tab=identity");
    await screen.findByRole("heading", { level: 1, name: "Profile" });
    await user.click(screen.getByRole("button", { name: /^Account menu/ }));
    await user.click(await screen.findByRole("menuitem", { name: "Settings" }));
    await waitFor(() => {
      expect(location()).toBe("/settings/search");
    });
  });

  it("opens on what the search uses as saved, and leaves the unsaved typing out of it", async () => {
    fakeSession(member);
    fakeProfile();
    const user = userEvent.setup();
    renderApp("/settings/search");
    const summary = await screen.findByRole("region", {
      name: "Your search at a glance",
    });
    const figure = (label: string) =>
      within(summary).getByText(label).closest("[data-slot=key-figure]");
    expect(figure("Job titles")).toHaveTextContent(
      "Job titles2applied ai, llm",
    );
    expect(figure("Places")).toHaveTextContent("Places2Paris, Remote");
    expect(figure("Minimum fit")).toHaveTextContent("Minimum fit70");
    expect(figure("Automatic search")).toHaveTextContent(
      "Automatic searchOffSet it in Jobs",
    );
    // It comes before the form, at the top of the page.
    const form = screen.getByRole("form", { name: "Search" });
    expect(
      summary.compareDocumentPosition(form) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();

    await user.type(
      screen.getByLabelText("New term for Job titles"),
      "ai engineer{enter}",
    );
    expect(figure("Job titles")).toHaveTextContent(
      "Job titles2applied ai, llm",
    );
    await user.click(within(form).getByRole("button", { name: "Save search" }));
    await screen.findByText("Search saved.");
    await waitFor(() => {
      expect(figure("Job titles")).toHaveTextContent(
        "Job titles3applied ai, llm and 1 more",
      );
    });
  });
});
