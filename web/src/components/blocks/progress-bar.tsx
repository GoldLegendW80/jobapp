import { useId, type ReactNode } from "react";

import { Progress } from "@/components/ui/progress";
import { cn } from "@/lib/utils";

/**
 * A named value as a rounded bar: the name and a line under it, the value large at the right, and
 * the bar in the accent on a light track. The value is always written, so the bar is never the
 * only way to read it.
 */
export function ProgressBar({
  label,
  detail,
  value,
  max = 100,
  valueText,
  className,
}: {
  label: ReactNode;
  detail?: ReactNode;
  value: number;
  max?: number;
  /** The value as words, when the number alone does not say it ("4 of 7"). */
  valueText?: string;
  className?: string;
}) {
  const id = useId();
  const share = max > 0 ? Math.min(100, Math.max(0, (value / max) * 100)) : 0;
  const words = valueText ?? String(value);
  return (
    <div
      className={cn(
        "grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3.5 gap-y-1.5",
        className,
      )}
    >
      <div className="flex min-w-0 flex-col">
        <span id={id} className="truncate text-[15px] font-semibold">
          {label}
        </span>
        {detail ? (
          <span className="text-[13px] text-muted-foreground">{detail}</span>
        ) : null}
      </div>
      <span
        aria-hidden="true"
        className="text-right text-[1.625rem] leading-none font-semibold tabular-nums"
      >
        {words}
      </span>
      <Progress
        value={share}
        aria-labelledby={id}
        getValueLabel={() => words}
        className="col-span-2 h-3"
      />
    </div>
  );
}
