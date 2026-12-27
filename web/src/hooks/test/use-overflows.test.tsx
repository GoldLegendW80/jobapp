import { act, render, screen } from "@testing-library/react";
import { useState, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useOverflows } from "@/hooks/use-overflows";

/** The observers the hook makes, driven by hand: jsdom lays nothing out and never calls them. */
let resizes: { callback: () => void; watched: Set<Element> }[] = [];
let mutations: (() => void)[] = [];

class FakeResizeObserver {
  watched = new Set<Element>();
  constructor(callback: () => void) {
    resizes.push({ callback, watched: this.watched });
  }
  observe(element: Element) {
    this.watched.add(element);
  }
  unobserve(element: Element) {
    this.watched.delete(element);
  }
  disconnect() {
    this.watched.clear();
  }
}

class FakeMutationObserver {
  constructor(callback: () => void) {
    mutations.push(callback);
  }
  observe() {}
  disconnect() {}
  takeRecords() {
    return [];
  }
}

/** The content height of the box under test; its own box is 300 px high. */
let content = 0;
const real = {
  resize: globalThis.ResizeObserver,
  mutation: globalThis.MutationObserver,
};

beforeEach(() => {
  resizes = [];
  mutations = [];
  content = 200;
  // The test setup defines ResizeObserver writable but not configurable: assign, do not stub.
  globalThis.ResizeObserver =
    FakeResizeObserver as unknown as typeof ResizeObserver;
  globalThis.MutationObserver =
    FakeMutationObserver as unknown as typeof MutationObserver;
  vi.spyOn(HTMLElement.prototype, "scrollHeight", "get").mockImplementation(
    () => content,
  );
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(300);
});

afterEach(() => {
  globalThis.ResizeObserver = real.resize;
  globalThis.MutationObserver = real.mutation;
  vi.restoreAllMocks();
});

function Box({ children }: { children: ReactNode }) {
  const [box, setBox] = useState<HTMLDivElement | null>(null);
  const overflows = useOverflows(box);
  return (
    <div ref={setBox} data-testid="box" data-overflows={String(overflows)}>
      {children}
    </div>
  );
}

const box = () => screen.getByTestId("box");
const resize = () => {
  act(() => {
    for (const one of resizes) one.callback();
  });
};

describe("useOverflows", () => {
  it("follows a resize of the box or of a child, both ways", () => {
    render(
      <Box>
        <p>One run</p>
      </Box>,
    );
    expect(box()).toHaveAttribute("data-overflows", "false");
    expect(resizes[0]?.watched).toContain(box());
    expect(resizes[0]?.watched).toContain(screen.getByText("One run"));

    content = 900;
    resize();
    expect(box()).toHaveAttribute("data-overflows", "true");

    content = 300;
    resize();
    expect(box()).toHaveAttribute("data-overflows", "false");
  });

  it("watches a child added later, and measures when the children change", () => {
    const { rerender } = render(
      <Box>
        <p>One run</p>
      </Box>,
    );
    rerender(
      <Box>
        <p>One run</p>
        <p>Another run</p>
      </Box>,
    );
    content = 900;
    act(() => {
      for (const changed of mutations) changed();
    });
    expect(box()).toHaveAttribute("data-overflows", "true");
    expect(resizes[0]?.watched).toContain(screen.getByText("Another run"));
  });
});
