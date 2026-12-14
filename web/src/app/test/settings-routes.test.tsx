import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";

import { admin, fakeSession, member } from "@/test/auth";
import { renderApp } from "@/test/render";
import { server } from "@/test/server";

const settingsTabs = async () =>
  within(await screen.findByRole("tablist", { name: "Settings" })).getAllByRole(
    "tab",
  );

describe("Settings, one place", () => {
  it.each([
    ["/settings", "/settings/search"],
    ["/account", "/settings/account"],
    // The Gmail callback's query (gmail-card.test.tsx) and the Adzuna key's place, a hash.
    ["/account?keep=1", "/settings/account?keep=1"],
    ["/account#adzuna-key", "/settings/account#adzuna-key"],
    [
      "/account?profile_site=https%3A%2F%2Fjobs.example.org%2F",
      "/settings/account?profile_site=https%3A%2F%2Fjobs.example.org%2F",
    ],
  ])("leads %s to %s, its tab", async (from, to) => {
    fakeSession(member);
    const { location } = renderApp(from);
    await waitFor(() => {
      expect(location()).toBe(to);
    });
    expect(
      await screen.findByRole("heading", { level: 1, name: "Settings" }),
    ).toBeInTheDocument();
  });

  it("keeps the search and applying settings at their addresses, as tabs", async () => {
    fakeSession(member);
    const { location } = renderApp("/settings/applications");
    const tab = (name: string) =>
      screen.getByRole("tab", { name, selected: true });
    await waitFor(() => {
      expect(tab("Applying")).toBeInTheDocument();
    });
    expect(location()).toBe("/settings/applications");
  });

  it("shows Search, Applying and Account to a member, each saying what it is for", async () => {
    fakeSession(member);
    const user = userEvent.setup();
    const { location } = renderApp("/settings/search");
    expect((await settingsTabs()).map((tab) => tab.textContent)).toEqual([
      "Search",
      "Applying",
      "Account",
    ]);
    expect(
      screen.getByText(/^What the search looks for and where/),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Account" }));
    await waitFor(() => {
      expect(location()).toBe("/settings/account");
    });
    expect(
      await screen.findByText(/^The model key your assistants run on/),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Applying" }));
    await waitFor(() => {
      expect(location()).toBe("/settings/applications");
    });
    expect(
      await screen.findByText(/^What Apply and a Like do/),
    ).toBeInTheDocument();
  });

  it("adds Admin for an admin, open on every admin view, with Users and Agents under it", async () => {
    fakeSession(admin);
    server.use(
      http.get("*/api/admin/agents", () =>
        HttpResponse.json({ items: [], categories: [] }),
      ),
    );
    renderApp("/admin/agents");
    expect((await settingsTabs()).map((tab) => tab.textContent)).toEqual([
      "Search",
      "Applying",
      "Account",
      "Admin",
    ]);
    expect(
      screen.getByRole("tab", { name: "Admin", selected: true }),
    ).toBeInTheDocument();
    expect(
      within(screen.getByRole("tablist", { name: "Admin views" })).getByRole(
        "tab",
        { name: "Agents", selected: true },
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Who can sign in, and how the app's agents run."),
    ).toBeInTheDocument();
  });
});
