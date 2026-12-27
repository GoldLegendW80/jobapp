import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { FitPanel } from "@/components/blocks/fit-panel";

/** jsdom lays nothing out: give every element the content and box heights of a case. */
function heights(content: number, box: number) {
  vi.spyOn(HTMLElement.prototype, "scrollHeight", "get").mockReturnValue(
    content,
  );
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(box);
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("FitPanel, the one scrolling block", () => {
  it("is a named tab stop while what it holds is taller than its box", () => {
    heights(900, 300);
    render(
      <FitPanel fit label="Runs">
        <p>Run 1</p>
      </FitPanel>,
    );
    expect(screen.getByRole("region", { name: "Runs" })).toHaveAttribute(
      "tabindex",
      "0",
    );
  });

  it("is no tab stop while what it holds fits", () => {
    heights(300, 300);
    render(
      <FitPanel fit label="Runs">
        <p>Run 1</p>
      </FitPanel>,
    );
    expect(screen.getByRole("region", { name: "Runs" })).not.toHaveAttribute(
      "tabindex",
    );
  });

  it("is no tab stop and no region without a name, even while it overflows", () => {
    heights(900, 300);
    render(
      <FitPanel fit>
        <p>Run 1</p>
      </FitPanel>,
    );
    expect(screen.queryByRole("region")).toBeNull();
    expect(document.querySelector("[tabindex]")).toBeNull();
  });

  it("lays its content in its parent's flow, with no region and no tab stop, when it does not scroll", () => {
    heights(900, 300);
    render(
      <FitPanel fit={false} label="Runs">
        <p>Run 1</p>
      </FitPanel>,
    );
    expect(screen.queryByRole("region")).toBeNull();
    expect(screen.getByText("Run 1").parentElement).toHaveClass("contents");
    expect(document.querySelector("[tabindex]")).toBeNull();
  });
});
