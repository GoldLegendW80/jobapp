import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { admin, fakeSession, member } from "@/test/auth";
import { renderApp } from "@/test/render";

describe("App shell", () => {
  it("renders one banner, one main landmark and a level one heading", async () => {
    fakeSession(admin);
    renderApp("/");
    expect(
      await screen.findByRole("heading", { level: 1, name: /^Welcome back/ }),
    ).toBeInTheDocument();
    expect(screen.getAllByRole("main")).toHaveLength(1);
    expect(
      within(screen.getByRole("banner")).getByRole("button", {
        name: /^Account menu/,
      }),
    ).toBeInTheDocument();
    expect(
      within(screen.getByRole("navigation", { name: "Main" })).getByRole(
        "link",
        { name: "Overview" },
      ),
    ).toHaveAttribute("href", "/overview");
  });

  it("sends / to the Overview, the home page", async () => {
    fakeSession(member);
    const { location } = renderApp("/");
    await screen.findByRole("heading", { level: 1, name: /^Welcome back/ });
    expect(location()).toBe("/overview");
  });

  it("lists the main navigation in its groups and marks Jobs current", async () => {
    fakeSession(admin);
    renderApp("/jobs");
    await screen.findByRole("heading", { level: 1, name: "Jobs" });
    const links = within(
      screen.getByRole("navigation", { name: "Main" }),
    ).getAllByRole("link");
    expect(links.map((link) => link.textContent)).toEqual([
      "Overview",
      "Jobs",
      "Discover",
      "Applications",
      "Activity",
      "Profile",
      "Settings",
    ]);
    expect(links[1]).toHaveAttribute("aria-current", "page");
    expect(
      links.filter((link) => link.getAttribute("aria-current") === "page"),
    ).toHaveLength(1);
  });

  it("reads Server reachable from a mocked /api/health in the footer", async () => {
    fakeSession(admin);
    renderApp("/");
    const footer = await screen.findByRole("contentinfo");
    expect(
      await within(footer).findByText("Server reachable"),
    ).toBeInTheDocument();
    // Help and contact are one click away from every signed in page.
    expect(
      within(footer).getByRole("link", { name: "Privacy and contact" }),
    ).toHaveAttribute("href", "/privacy");
  });

  it("uses no dash separators in visible text", async () => {
    fakeSession(admin);
    const { container } = renderApp("/");
    await screen.findByText("Server reachable");
    expect(container.textContent).not.toMatch(/[–—]| - /);
  });
});
