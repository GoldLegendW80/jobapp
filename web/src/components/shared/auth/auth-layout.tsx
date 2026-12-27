import type { ReactNode } from "react";

import { Brand } from "@/components/blocks/brand";
import { FitPanel } from "@/components/blocks/fit-panel";
import { PanelFrame } from "@/components/blocks/panel-frame";

/** Frame of the sign in pages, in the panel of the new look: the app's mark, a link home, above
 * one centred card. */
export function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <PanelFrame>
      <div className="flex flex-1 flex-col items-center px-4 py-10 sm:py-16 fit:min-h-0 fit:py-10">
        <Brand to="/" className="mb-6 bg-transparent sm:mb-8" />
        {/* A long form scrolls here, under the mark, never the panel. */}
        <main className="w-full max-w-sm fit:flex fit:min-h-0 fit:flex-1 fit:flex-col">
          <FitPanel label="Sign in">{children}</FitPanel>
        </main>
      </div>
    </PanelFrame>
  );
}
