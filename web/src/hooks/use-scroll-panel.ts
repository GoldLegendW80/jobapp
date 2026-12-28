import {
  createContext,
  useContext,
  useEffect,
  useLayoutEffect,
  useRef,
} from "react";
import { NavigationType, useLocation, useNavigationType } from "react-router";

/**
 * What scrolls the page: on a wide screen the white panel of the frame (the window stays still,
 * the dark frame around it), on a phone the window, given here as `null`.
 */
export const ScrollPanelContext = createContext<HTMLElement | null>(null);

/** The panel that scrolls the page, or `null` when the window does. */
export function useScrollPanel(): HTMLElement | null {
  return useContext(ScrollPanelContext);
}

/** Where each page was left in a panel, by path: kept across panels, as a page may bring its own frame. */
const positions = new Map<string, number>();

/**
 * The router's ScrollRestoration for a panel, which it does not see: a new page opens at the
 * panel's top, Back to a page seen before returns to where it was left, kept per path, so a change
 * of the filters in the address keeps the position too. The panel and its focus stay as they are.
 */
export function usePanelScrollRestoration(panel: HTMLElement | null) {
  const { pathname } = useLocation();
  const navigation = useNavigationType();
  const shown = useRef<string | null>(null);

  // Read on scroll: by the time the address changes, the next page may have clamped the panel.
  useEffect(() => {
    if (!panel) return;
    const remember = () => {
      if (shown.current !== null) positions.set(shown.current, panel.scrollTop);
    };
    panel.addEventListener("scroll", remember, { passive: true });
    return () => {
      panel.removeEventListener("scroll", remember);
    };
  }, [panel]);

  useLayoutEffect(() => {
    if (!panel || shown.current === pathname) return;
    shown.current = pathname;
    scrollPanelTo(
      panel,
      navigation === NavigationType.Pop ? (positions.get(pathname) ?? 0) : 0,
    );
  }, [panel, pathname, navigation]);
}

function scrollPanelTo(panel: HTMLElement, top: number) {
  panel.scrollTop = top;
}

/**
 * A wheel turned down over `element` scrolls the shell's panel first, up to the panel's end, and
 * only then what is under the pointer: one turn hides what stands above a tall block (TALL of
 * fit-area.tsx). Turned up, the block scrolls back first, then the panel, as browsers do.
 */
export function usePanelScrollsFirst(element: HTMLElement | null, on: boolean) {
  const panel = useScrollPanel();
  useEffect(() => {
    if (!on || !element || !panel) return;
    const wheel = (event: WheelEvent) => {
      // ctrlKey: a pinch, which zooms; not cancelable: a gesture already chained to the panel.
      if (
        event.deltaY <= 0 ||
        event.ctrlKey ||
        !event.cancelable ||
        event.defaultPrevented
      )
        return;
      const left = panel.scrollHeight - panel.clientHeight - panel.scrollTop;
      if (left < 1) return;
      event.preventDefault();
      const step =
        event.deltaMode === 1
          ? event.deltaY * 16
          : event.deltaMode === 2
            ? panel.clientHeight
            : event.deltaY;
      panel.scrollTop += Math.min(step, left);
    };
    element.addEventListener("wheel", wheel, { passive: false });
    return () => {
      element.removeEventListener("wheel", wheel);
    };
  }, [element, panel, on]);
}
