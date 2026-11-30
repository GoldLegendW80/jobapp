import type { ReactNode } from "react";

/**
 * The new look without the signed in shell, for the pages before sign in: the dark frame on the
 * grey ground around one white panel, as the shell draws it but with no sidebar. A phone shows
 * the panel alone, edge to edge.
 */
export function PanelFrame({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-dvh bg-background sm:bg-transparent sm:p-3 xl:p-6">
      <div className="mx-auto flex min-h-dvh flex-col sm:min-h-[calc(100dvh-1.5rem)] sm:max-w-[100rem] sm:rounded-[1.75rem] sm:bg-frame sm:p-3 xl:min-h-[calc(100dvh-3rem)]">
        <div className="flex min-w-0 flex-1 flex-col bg-background sm:rounded-[1.375rem]">
          {children}
        </div>
      </div>
    </div>
  );
}
