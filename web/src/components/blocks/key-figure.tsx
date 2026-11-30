import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

import { StatusPill } from "./status-pill";

/** A change since a moment, in words ("+69 new"); its tone only tints the pill. */
export interface Delta {
  text: string;
  tone: "good" | "bad" | "neutral";
}

const DELTA_TONE = {
  good: "success",
  bad: "danger",
  neutral: "neutral",
} as const;

/**
 * One key figure: its label, the value large, an icon in a grey circle, and under it a delta pill
 * and a note that says against what ("from this morning").
 */
export function KeyFigure({
  label,
  value,
  icon: Icon,
  delta,
  note,
  className,
}: {
  label: string;
  value: ReactNode;
  icon?: LucideIcon;
  delta?: Delta;
  note?: ReactNode;
  className?: string;
}) {
  return (
    <div
      data-slot="key-figure"
      className={cn(
        "flex min-w-0 flex-col gap-2 rounded-xl border bg-card px-[1.125rem] py-4 text-card-foreground",
        className,
      )}
    >
      <div className="flex items-center justify-between gap-3">
        <span className="text-sm text-muted-foreground">{label}</span>
        {Icon ? (
          <span
            aria-hidden="true"
            className="flex size-9 shrink-0 items-center justify-center rounded-full bg-secondary text-secondary-foreground"
          >
            <Icon className="size-4" />
          </span>
        ) : null}
      </div>
      <span className="text-[2rem] leading-tight font-semibold tracking-tight tabular-nums">
        {value}
      </span>
      {delta || note ? (
        <p className="flex flex-wrap items-center gap-1.5 text-[13px] text-muted-foreground">
          {delta ? (
            <StatusPill
              tone={DELTA_TONE[delta.tone]}
              className="rounded-sm px-1.5 py-0 text-[13px] font-semibold"
            >
              {delta.text}
            </StatusPill>
          ) : null}
          {note}
        </p>
      ) : null}
    </div>
  );
}
