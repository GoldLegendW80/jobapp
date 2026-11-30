import type { ReactNode } from "react";
import {
  Bar,
  BarChart as Bars,
  XAxis,
  YAxis,
  type TooltipContentProps,
} from "recharts";

import {
  ChartContainer,
  ChartTooltip,
  type ChartConfig,
} from "@/components/ui/chart";
import { cn } from "@/lib/utils";

/** One bar: its label under it, its value, and the part of it shown darker ("of which new"). */
export interface BarDatum {
  label: string;
  value: number;
  part?: number;
}

const CONFIG = {
  rest: { color: "var(--brand)" },
  part: { color: "color-mix(in srgb, var(--frame) 18%, var(--brand))" },
  track: { color: "var(--muted)" },
} satisfies ChartConfig;

const RADIUS = 10;

/**
 * Rounded bars on a light track, the accent for the value and a darker share for its part, with
 * the axis at the left and a legend in words under it. The highlighted bar (or the one under the
 * pointer) shows its figures in a dark tooltip. A screen reader reads the figures as a list.
 */
export function BarChart({
  label,
  bars,
  valueName,
  partName,
  highlight,
  className,
}: {
  /** What the chart shows, its accessible name. */
  label: string;
  bars: readonly BarDatum[];
  /** The value's name in the tooltip, the legend and the list ("Found"). */
  valueName: string;
  /** The part's name ("Of which new"), when the bars have one. */
  partName?: string;
  /** The index of the bar whose tooltip shows until the pointer moves to another. */
  highlight?: number;
  className?: string;
}) {
  const parted = partName !== undefined;
  const data = bars.map((bar) => {
    const part = parted ? Math.min(bar.part ?? 0, bar.value) : 0;
    return { ...bar, part, rest: bar.value - part };
  });
  const words = (bar: BarDatum) =>
    `${bar.label}: ${String(bar.value)} ${valueName.toLowerCase()}` +
    (parted && bar.part !== undefined
      ? `, ${String(bar.part)} ${partName.toLowerCase()}`
      : "");
  return (
    <figure aria-label={label} className={cn("flex flex-col gap-3", className)}>
      <ul className="sr-only">
        {bars.map((bar, index) => (
          <li key={`${bar.label}-${String(index)}`}>{words(bar)}</li>
        ))}
      </ul>
      <ChartContainer
        aria-hidden="true"
        config={CONFIG}
        className="aspect-auto h-64 w-full"
      >
        <Bars data={data} margin={{ top: 64, left: 0, right: 0, bottom: 0 }}>
          <YAxis
            tickLine={false}
            axisLine={false}
            width={36}
            allowDecimals={false}
          />
          <XAxis
            dataKey="label"
            tickLine={false}
            axisLine={false}
            tickMargin={8}
          />
          <ChartTooltip
            cursor={false}
            // The tooltip rides in the margin above the bars, never over a neighbour.
            position={{ y: 4 }}
            defaultIndex={highlight}
            content={(props: TooltipContentProps) => (
              <Tip {...props} valueName={valueName} partName={partName} />
            )}
          />
          {parted ? (
            <Bar
              dataKey="part"
              stackId="bar"
              fill="var(--color-part)"
              background={{ fill: "var(--color-track)", radius: RADIUS }}
              radius={[0, 0, RADIUS, RADIUS]}
              maxBarSize={44}
              isAnimationActive={false}
            />
          ) : null}
          <Bar
            dataKey="rest"
            stackId="bar"
            fill="var(--color-rest)"
            background={
              parted
                ? undefined
                : { fill: "var(--color-track)", radius: RADIUS }
            }
            radius={parted ? [RADIUS, RADIUS, 0, 0] : RADIUS}
            maxBarSize={44}
            isAnimationActive={false}
          />
        </Bars>
      </ChartContainer>
      <div
        aria-hidden="true"
        className="flex flex-wrap gap-4 text-[13px] text-muted-foreground"
      >
        <Key color="var(--brand)">{valueName}</Key>
        {parted ? (
          <Key color="color-mix(in srgb, var(--frame) 18%, var(--brand))">
            {partName}, darker
          </Key>
        ) : null}
      </div>
    </figure>
  );
}

function Key({ color, children }: { color: string; children: ReactNode }) {
  return (
    <span className="flex items-center gap-1.5">
      <svg aria-hidden="true" viewBox="0 0 10 10" className="size-2.5">
        <rect width="10" height="10" rx="3" fill={color} />
      </svg>
      {children}
    </span>
  );
}

/** The dark tooltip: the bar's value and its part, each named. */
function Tip({
  active,
  payload,
  valueName,
  partName,
}: TooltipContentProps & {
  valueName: string;
  partName?: string;
}) {
  const datum = payload[0]?.payload as BarDatum | undefined;
  if (!active || !datum) return null;
  return (
    <div className="flex gap-3.5 rounded-[0.625rem] bg-frame px-3 py-2 whitespace-nowrap text-white shadow-md">
      <Figure name={valueName} value={datum.value} />
      {partName !== undefined && datum.part !== undefined ? (
        <Figure name={partName} value={datum.part} />
      ) : null}
    </div>
  );
}

function Figure({ name, value }: { name: string; value: number }) {
  return (
    <span className="flex flex-col">
      <span className="text-[11px] text-white/80">{name}</span>
      <span className="text-sm font-semibold tabular-nums">{value}</span>
    </span>
  );
}
