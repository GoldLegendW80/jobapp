import { useState, type CSSProperties, type ReactNode } from "react";

import {
  ScrollPanelContext,
  usePanelScrollRestoration,
} from "@/hooks/use-scroll-panel";
import { cn } from "@/lib/utils";

/**
 * The white panel of a frame. With `scrolls` (a wide screen) it scrolls its own content inside
 * the frame, which fills the window, and opens each page at its top; its parent must give it a
 * fixed height. Without (a phone) the window scrolls the page, as the router restores it.
 * `useScrollPanel` tells the page which of the two scrolls it.
 */
export function ScrollPanel({
  scrolls,
  className,
  style,
  children,
}: {
  scrolls: boolean;
  className?: string;
  style?: CSSProperties;
  children: ReactNode;
}) {
  const [element, setElement] = useState<HTMLDivElement | null>(null);
  const panel = scrolls ? element : null;
  usePanelScrollRestoration(panel);
  return (
    <ScrollPanelContext.Provider value={panel}>
      <div
        ref={setElement}
        data-scroll-panel={scrolls ? "" : undefined}
        // Relative: absolute `sr-only` text deep in a page would otherwise make the window taller.
        className={cn(className, scrolls && "relative overflow-y-auto")}
        style={style}
      >
        {children}
      </div>
    </ScrollPanelContext.Provider>
  );
}
