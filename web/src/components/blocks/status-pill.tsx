import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

export type PillTone =
  "neutral" | "accent" | "success" | "warning" | "info" | "danger";

const TONES: Record<PillTone, string> = {
  neutral: "bg-secondary",
  accent: "bg-brand text-brand-foreground",
  success: "bg-success/15",
  warning: "bg-warning/15",
  info: "bg-info/15",
  danger: "bg-destructive/15",
};

/**
 * A state in a small tinted pill: dark text on a light tint (light text on a dark one in the dark
 * theme), so the words always read at 4.5:1. The words say the state; the tint only helps the eye.
 */
export function StatusPill({
  tone = "neutral",
  className,
  children,
}: {
  tone?: PillTone;
  className?: string;
  children: ReactNode;
}) {
  return (
    <span
      data-slot="status-pill"
      data-tone={tone}
      className={cn(
        "inline-flex w-fit shrink-0 items-center gap-1 rounded-full px-2.5 py-1 text-xs font-medium whitespace-nowrap text-foreground [&>svg]:size-3",
        TONES[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}
