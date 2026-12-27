import type { ReactNode } from "react";

import { useIsPhone } from "@/hooks/use-media-query";
import { cn } from "@/lib/utils";

import { ScrollPanel } from "./scroll-panel";

/**
 * The new look without the signed in shell, for the pages before sign in: the dark frame filling
 * the window exactly around one white panel, which scrolls the page inside it, as the shell draws
 * it but with no sidebar. A phone shows the panel alone, edge to edge, and the window scrolls it.
 */
export function PanelFrame({ children }: { children: ReactNode }) {
  const phone = useIsPhone();
  return (
    <div
      className={cn(
        "flex flex-col",
        phone ? "min-h-dvh bg-background" : "h-dvh bg-frame p-3",
      )}
    >
      <ScrollPanel
        scrolls={!phone}
        className={cn(
          "flex min-w-0 flex-1 flex-col bg-background",
          !phone && "rounded-[1.375rem] fit:overflow-hidden",
        )}
      >
        {children}
      </ScrollPanel>
    </div>
  );
}
