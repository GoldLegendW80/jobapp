import { render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import {
  ScrollPanelContext,
  usePanelScrollsFirst,
} from "@/hooks/use-scroll-panel";

/** A panel of 500 px showing 1000 px of content, laid out by hand: jsdom lays nothing out. */
function panelOf(scrollTop = 0) {
  const panel = document.createElement("div");
  Object.defineProperty(panel, "scrollHeight", { value: 1000 });
  Object.defineProperty(panel, "clientHeight", { value: 500 });
  panel.scrollTop = scrollTop;
  return panel;
}

function Tall({ on }: { on: boolean }) {
  const [box, setBox] = useState<HTMLDivElement | null>(null);
  usePanelScrollsFirst(box, on);
  return <div ref={setBox} data-testid="tall" />;
}

function renderIn(panel: HTMLElement, on = true) {
  render(
    <ScrollPanelContext.Provider value={panel}>
      <Tall on={on} />
    </ScrollPanelContext.Provider>,
  );
  return screen.getByTestId("tall");
}

/** Turns the wheel over `element`; true when the hook took the event from what is under it. */
function wheel(element: HTMLElement, init: WheelEventInit) {
  const event = new WheelEvent("wheel", {
    bubbles: true,
    cancelable: true,
    ...init,
  });
  element.dispatchEvent(event);
  return event.defaultPrevented;
}

describe("usePanelScrollsFirst", () => {
  it("scrolls the panel first when the wheel turns down over the block", () => {
    const panel = panelOf();
    const tall = renderIn(panel);
    expect(wheel(tall, { deltaY: 120 })).toBe(true);
    expect(panel.scrollTop).toBe(120);
  });

  it("stops at the panel's end, and then leaves the wheel to the block", () => {
    const panel = panelOf(450);
    const tall = renderIn(panel);
    expect(wheel(tall, { deltaY: 120 })).toBe(true);
    expect(panel.scrollTop).toBe(500);
    expect(wheel(tall, { deltaY: 120 })).toBe(false);
    expect(panel.scrollTop).toBe(500);
  });

  it("counts a wheel that turns by lines in lines of 16 px", () => {
    const panel = panelOf();
    const tall = renderIn(panel);
    expect(wheel(tall, { deltaY: 3, deltaMode: 1 })).toBe(true);
    expect(panel.scrollTop).toBe(48);
  });

  it("leaves a wheel turned up, a pinch and a sideways turn to the browser", () => {
    const panel = panelOf(200);
    const tall = renderIn(panel);
    expect(wheel(tall, { deltaY: -120 })).toBe(false);
    expect(wheel(tall, { deltaY: 120, ctrlKey: true })).toBe(false);
    expect(wheel(tall, { deltaX: 120 })).toBe(false);
    expect(panel.scrollTop).toBe(200);
  });

  it("leaves a wheel that cannot be cancelled, or that an inner element took, where it is", () => {
    const panel = panelOf();
    const tall = renderIn(panel);
    expect(wheel(tall, { deltaY: 120, cancelable: false })).toBe(false);
    const inner = document.createElement("div");
    tall.append(inner);
    inner.addEventListener("wheel", (event) => {
      event.preventDefault();
    });
    wheel(inner, { deltaY: 120 });
    expect(panel.scrollTop).toBe(0);
  });

  it("does nothing off a window that fits the screen", () => {
    const panel = panelOf();
    const tall = renderIn(panel, false);
    expect(wheel(tall, { deltaY: 120 })).toBe(false);
    expect(panel.scrollTop).toBe(0);
  });
});
