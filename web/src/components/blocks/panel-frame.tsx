import type { ReactNode } from "react";

/**
 * The new look without the signed in shell, for the pages before sign in: the dark frame filling
 * the whole window around one white panel, as the shell draws it but with no sidebar. A phone shows
 * the panel alone, edge to edge.
 */
export function PanelFrame({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-dvh bg-background sm:bg-frame">
      <div className="flex min-h-dvh flex-col sm:p-3">
        <div className="flex min-w-0 flex-1 flex-col bg-background sm:rounded-[1.375rem]">
          {children}
        </div>
      </div>
    </div>
  );
}
