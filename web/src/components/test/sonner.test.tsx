import { act, fireEvent, render, screen } from "@testing-library/react";
import { toast } from "sonner";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { Toaster, TOAST_MS } from "@/components/ui/sonner";

// Past the end of the toast's exit animation, so it has left the page.
const EXIT_MS = 1000;

async function wait(ms: number) {
  await act(() => vi.advanceTimersByTimeAsync(ms));
}

// The Toaster adds a toast on the next tick.
async function show(
  message: string,
  options: Parameters<typeof toast>[1] = {},
) {
  render(<Toaster />);
  toast(message, options);
  await wait(0);
  return screen.getByText(message);
}

describe("Toaster", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(async () => {
    toast.dismiss();
    await wait(EXIT_MS);
    vi.useRealTimers();
  });

  it("keeps every toast 3 seconds", async () => {
    expect(TOAST_MS).toBe(3000);
    await show("Threshold saved.");
    await wait(TOAST_MS - 200);
    expect(screen.getByText("Threshold saved.")).toBeInTheDocument();
    await wait(200 + EXIT_MS);
    expect(screen.queryByText("Threshold saved.")).not.toBeInTheDocument();
  });

  it("keeps an undo toast 3 seconds too", async () => {
    await show("Posting passed.", {
      action: { label: "Undo", onClick: () => undefined },
    });
    await wait(TOAST_MS + EXIT_MS);
    expect(screen.queryByText("Posting passed.")).not.toBeInTheDocument();
  });

  it.each([
    [
      "the pointer rests on it",
      (toasts: Element) => {
        fireEvent.mouseEnter(toasts);
      },
    ],
    [
      "it is pressed",
      (toasts: Element) => {
        fireEvent.pointerDown(toasts);
      },
    ],
    [
      "Alt+T reaches it",
      () => {
        fireEvent.keyDown(document, { altKey: true, code: "KeyT" });
      },
    ],
  ])("pauses while %s", async (_while, pause) => {
    const shown = await show("Application sent.");
    pause(shown.closest("[data-sonner-toaster]")!);
    await wait(TOAST_MS * 3);
    expect(screen.getByText("Application sent.")).toBeInTheDocument();
  });

  it("closes a toast with its cross", async () => {
    await show("Link copied.");
    const close = screen.getByRole("button", {
      name: "Close the notification",
    });
    fireEvent.click(close);
    await wait(EXIT_MS);
    expect(screen.queryByText("Link copied.")).not.toBeInTheDocument();
  });

  it("gives each toast its own cross", async () => {
    render(<Toaster />);
    toast.success("Application sent.");
    toast.error("Sign out failed. Server unreachable. Try again.");
    await wait(0);
    expect(
      screen.getAllByRole("button", { name: "Close the notification" }),
    ).toHaveLength(2);
  });
});
