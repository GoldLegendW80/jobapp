import { act, fireEvent, render, screen } from "@testing-library/react";
import {
  createMemoryRouter,
  Link,
  Outlet,
  RouterProvider,
  useLocation,
} from "react-router";
import { describe, expect, it } from "vitest";

import { ScrollPanel } from "@/components/blocks/scroll-panel";
import { useScrollPanel } from "@/hooks/use-scroll-panel";

function Where() {
  const { pathname } = useLocation();
  const panel = useScrollPanel();
  return (
    <p>
      {pathname} scrolled by {panel ? "the panel" : "the window"}
    </p>
  );
}

function at(scrolls: boolean, path = "/first") {
  const router = createMemoryRouter(
    [
      {
        element: (
          <ScrollPanel scrolls={scrolls}>
            <Link to="/second">Second</Link>
            <Outlet />
          </ScrollPanel>
        ),
        children: [
          { path: "/first", element: <Where /> },
          { path: "/second", element: <Where /> },
        ],
      },
    ],
    { initialEntries: [path] },
  );
  render(<RouterProvider router={router} />);
  return router;
}

/** The panel, scrolled to `top` as a person would (jsdom lays nothing out but keeps the value). */
function scrollPanel(top: number) {
  const panel = document.querySelector<HTMLElement>("[data-scroll-panel]")!;
  panel.scrollTop = top;
  fireEvent.scroll(panel);
  return panel;
}

describe("the scroll panel", () => {
  it("scrolls the page on a wide screen, and tells the page so", () => {
    at(true);
    expect(
      screen.getByText("/first scrolled by the panel").parentElement,
    ).toHaveClass("overflow-y-auto");
  });

  it("leaves the window to scroll the page on a phone", () => {
    at(false);
    const page = screen.getByText("/first scrolled by the window");
    expect(page.parentElement).not.toHaveClass("overflow-y-auto");
    expect(document.querySelector("[data-scroll-panel]")).toBeNull();
  });

  it("opens a new page at its top, Back returns to where a page was left, and the focus stays", async () => {
    const router = at(true);
    const panel = scrollPanel(1600);
    const link = screen.getByRole("link", { name: "Second" });
    link.focus();
    await act(async () => {
      await router.navigate("/second");
    });
    screen.getByText("/second scrolled by the panel");
    expect(panel.scrollTop).toBe(0);
    // The same panel, not a new one, and the focus where the person left it.
    expect(document.querySelector("[data-scroll-panel]")).toBe(panel);
    expect(link).toHaveFocus();
    scrollPanel(300);
    await act(async () => {
      await router.navigate(-1);
    });
    screen.getByText("/first scrolled by the panel");
    expect(panel.scrollTop).toBe(1600);
    await act(async () => {
      await router.navigate(1);
    });
    expect(panel.scrollTop).toBe(300);
  });

  it("keeps the position when only the address's query changes", async () => {
    const router = at(true);
    const panel = scrollPanel(900);
    await act(async () => {
      await router.navigate("/first?filter=1");
    });
    expect(panel.scrollTop).toBe(900);
  });

  it("opens a page reached by a new link at its top even when it was seen before", async () => {
    const router = at(true);
    scrollPanel(700);
    await act(async () => {
      await router.navigate("/second");
    });
    const panel = scrollPanel(200);
    await act(async () => {
      await router.navigate("/first");
    });
    expect(panel.scrollTop).toBe(0);
  });
});
