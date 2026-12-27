import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";

import {
  Part,
  Parts,
  WithParts,
  type PartItem,
} from "@/components/blocks/parts";

const ALL: readonly PartItem[] = [
  { id: "apply", label: "How the app applies" },
  { id: "pause", label: "Pause and thresholds" },
  { id: "caps", label: "Company caps" },
  { id: "answers", label: "Saved answers" },
];

function Page({
  parts = ALL,
  opens,
  children,
}: {
  parts?: readonly PartItem[];
  opens?: string;
  children?: ReactNode;
}) {
  return (
    <Parts label="Test parts" parts={parts} opens={opens}>
      {parts.map((part) => (
        <Part key={part.id} id={part.id}>
          <p>{part.label} content</p>
        </Part>
      ))}
      {children}
    </Parts>
  );
}

const at = (path: string, page: ReactNode) =>
  render(<MemoryRouter initialEntries={[path]}>{page}</MemoryRouter>);

const open = () =>
  within(screen.getByRole("navigation", { name: "Test parts" }))
    .getAllByRole("button")
    .filter((button) => button.getAttribute("aria-current") === "true")
    .map((button) => button.textContent);

describe("Parts", () => {
  it("opens the first part of the current list, also when the list grows", () => {
    const { rerender } = at("/", <Page parts={ALL.slice(2)} />);
    expect(open()).toEqual(["Company caps"]);
    rerender(
      <MemoryRouter initialEntries={["/"]}>
        <Page />
      </MemoryRouter>,
    );
    expect(open()).toEqual(["How the app applies"]);
  });

  it("keeps the part the person picked when the list grows", async () => {
    const user = userEvent.setup();
    const { rerender } = at("/", <Page parts={ALL.slice(2)} />);
    await user.click(screen.getByRole("button", { name: "Saved answers" }));
    rerender(
      <MemoryRouter initialEntries={["/"]}>
        <Page />
      </MemoryRouter>,
    );
    expect(open()).toEqual(["Saved answers"]);
  });

  it("opens the part it is told to open first", () => {
    at("/?gmail=connected", <Page opens="pause" />);
    expect(open()).toEqual(["Pause and thresholds"]);
  });

  it("opens the part that holds the element the hash names", () => {
    at(
      "/account#adzuna-key",
      <Parts label="Test parts" parts={ALL}>
        <Part id="apply">
          <p>First</p>
        </Part>
        <Part id="answers">
          <div id="adzuna-key">The key</div>
        </Part>
      </Parts>,
    );
    expect(open()).toEqual(["Saved answers"]);
  });

  it("opens the part of an element the hash names once it is rendered", async () => {
    const page = (loaded: boolean) => (
      <MemoryRouter initialEntries={["/account#adzuna-key"]}>
        <Parts label="Test parts" parts={ALL}>
          <Part id="apply">
            <p>First</p>
          </Part>
          <Part id="caps">
            {loaded ? <div id="adzuna-key">The key</div> : <p>Loading</p>}
          </Part>
        </Parts>
      </MemoryRouter>
    );
    const { rerender } = render(page(false));
    expect(open()).toEqual(["How the app applies"]);
    rerender(page(true));
    await screen.findByText("The key");
    await expect.poll(open).toEqual(["Company caps"]);
  });

  describe("a field that turns invalid", () => {
    const form = (invalid: { pause?: boolean; apply?: boolean }) => (
      <MemoryRouter initialEntries={["/"]}>
        <Parts label="Test parts" parts={ALL}>
          <Part id="apply">
            <input aria-label="Name" aria-invalid={invalid.apply ?? false} />
          </Part>
          <Part id="pause">
            <input aria-label="Ceiling" aria-invalid={invalid.pause ?? false} />
          </Part>
        </Parts>
      </MemoryRouter>
    );

    it("opens its hidden part and takes the focus", async () => {
      const { rerender } = render(form({}));
      expect(open()).toEqual(["How the app applies"]);
      rerender(form({ pause: true }));
      await expect.poll(open).toEqual(["Pause and thresholds"]);
      expect(screen.getByRole("textbox", { name: "Ceiling" })).toHaveFocus();
    });

    it("leaves the open part open when it has an invalid field of its own", async () => {
      const { rerender } = render(form({ apply: true }));
      rerender(form({ pause: true, apply: true }));
      await screen.findByRole("textbox", { name: "Name" });
      // The observer's callback and the render it may ask for, before the open part is read.
      await act(async () => {
        await Promise.resolve();
      });
      expect(open()).toEqual(["How the app applies"]);
      expect(
        screen.getByRole("textbox", { name: "Ceiling" }),
      ).not.toHaveFocus();
    });
  });

  describe("what spans parts", () => {
    const page = (unsaved: boolean) => (
      <MemoryRouter initialEntries={["/"]}>
        <Parts label="Test parts" parts={ALL}>
          <Part id="apply">
            <p>First</p>
          </Part>
          <Part id="caps">
            <p>Caps</p>
          </Part>
          <WithParts parts={["caps"]} always={unsaved}>
            <button type="submit">Save caps</button>
          </WithParts>
        </Parts>
      </MemoryRouter>
    );
    // jsdom applies no style sheet: the class that hides it from 640 px up is the check.
    const hidden = () =>
      screen
        .getByRole("button", { name: "Save caps" })
        .parentElement?.classList.contains("sm:hidden");

    it("shows only with its parts, and on every part while unsaved", async () => {
      const user = userEvent.setup();
      const { rerender } = render(page(false));
      expect(hidden()).toBe(true);
      await user.click(screen.getByRole("button", { name: "Company caps" }));
      expect(hidden()).toBe(false);
      await user.click(
        screen.getByRole("button", { name: "How the app applies" }),
      );
      expect(hidden()).toBe(true);
      rerender(page(true));
      expect(hidden()).toBe(false);
    });
  });
});
