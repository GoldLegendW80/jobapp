import { useEffect, useState } from "react";

/**
 * Whether `element` holds more than it shows (its content is taller than its box), following
 * changes of its size and of its children's. A scrolling region is a tab stop only while this is
 * true: a region that fits, or that flows on a phone, would be a stop that never scrolls.
 */
export function useOverflows(element: HTMLElement | null): boolean {
  const [overflows, setOverflows] = useState(false);
  useEffect(() => {
    if (!element) return;
    const measure = () => {
      setOverflows(element.scrollHeight > element.clientHeight + 1);
    };
    const sizes = new ResizeObserver(measure);
    const watchChildren = () => {
      sizes.disconnect();
      sizes.observe(element);
      for (const child of element.children) sizes.observe(child);
      measure();
    };
    const children = new MutationObserver(watchChildren);
    children.observe(element, { childList: true });
    watchChildren();
    return () => {
      sizes.disconnect();
      children.disconnect();
    };
  }, [element]);
  return element !== null && overflows;
}
