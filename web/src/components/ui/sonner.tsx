import {
  CircleCheckIcon,
  InfoIcon,
  Loader2Icon,
  OctagonXIcon,
  TriangleAlertIcon,
} from "lucide-react";
import type * as React from "react";
import { Toaster as Sonner, type ToasterProps } from "sonner";

/** How long every toast stays (owner, 2026-12-17); sonner pauses it while hovered, pressed or
 * reached with Alt+T. */
export const TOAST_MS = 3000;

// A 24 px cross with a 40 px touch target, the phone's minimum (tasks/ui/todo.md, UI16).
const CLOSE_BUTTON =
  "after:absolute after:-inset-2 size-6! border-border! bg-popover! text-muted-foreground! hover:bg-accent! hover:text-accent-foreground! focus-visible:border-ring! focus-visible:ring-[3px]! focus-visible:ring-ring/50! focus-visible:outline-none";

// Clear of a notch on the right of a phone held sideways; 24 px is sonner's own margin.
const OFFSET = { right: "max(24px, env(safe-area-inset-right))" };

// The app follows the operating system theme (index.css), so the toaster does too: no theme
// provider, unlike the generated component, which read it from next-themes. Top right in the
// whole app (owner, 2026-11-07).
const Toaster = ({ ...props }: ToasterProps) => {
  return (
    <Sonner
      theme="system"
      position="top-right"
      duration={TOAST_MS}
      offset={OFFSET}
      closeButton
      toastOptions={{
        closeButtonAriaLabel: "Close the notification",
        classNames: { closeButton: CLOSE_BUTTON },
      }}
      className="toaster group"
      icons={{
        success: <CircleCheckIcon className="size-4" />,
        info: <InfoIcon className="size-4" />,
        warning: <TriangleAlertIcon className="size-4" />,
        error: <OctagonXIcon className="size-4" />,
        loading: <Loader2Icon className="size-4 animate-spin" />,
      }}
      style={
        {
          "--normal-bg": "var(--popover)",
          "--normal-text": "var(--popover-foreground)",
          "--normal-border": "var(--border)",
          "--border-radius": "var(--radius)",
        } as React.CSSProperties
      }
      {...props}
    />
  );
};

export { Toaster };
