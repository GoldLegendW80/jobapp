import { useId, type ReactNode } from "react";

import { cn } from "@/lib/utils";

import { FitPanel } from "./fit-panel";

/**
 * One part of a page: an h2, a line on what it holds, its own actions, then its content on one
 * surface (a Card, a table, a list of item cards; never a card in a card). `side` puts the
 * heading in a column beside the content, for settings: what a group does on the left, its
 * controls on the right. `fill` (a page that fits the screen) gives it the height its column
 * leaves, its content scrolling inside under the heading and the actions.
 */
export function Section({
  title,
  description,
  actions,
  layout = "stacked",
  fill = false,
  scrolls = true,
  className,
  children,
}: {
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  layout?: "stacked" | "side";
  fill?: boolean;
  /** With `fill`, false leaves the scrolling to the content, which takes the height left. */
  scrolls?: boolean;
  className?: string;
  children: ReactNode;
}) {
  const id = useId();
  const side = layout === "side";
  return (
    <section
      aria-labelledby={id}
      className={cn(
        "flex min-w-0 flex-col gap-3",
        fill && "min-h-0 flex-1",
        side &&
          "lg:grid lg:grid-cols-[minmax(0,18rem)_minmax(0,1fr)] lg:gap-x-10",
        className,
      )}
    >
      <div
        data-slot="section-header"
        className={cn(
          "flex flex-wrap items-end justify-between gap-x-4 gap-y-2",
          side && "lg:flex-col lg:items-start lg:justify-start",
        )}
      >
        <div className="flex min-w-0 flex-col gap-0.5">
          <h2 id={id} className="text-base font-medium tracking-tight">
            {title}
          </h2>
          {description ? (
            <p className="max-w-prose text-sm text-muted-foreground">
              {description}
            </p>
          ) : null}
        </div>
        {actions ? (
          <div className="flex flex-wrap items-center gap-2">{actions}</div>
        ) : null}
      </div>
      <FitPanel
        fit={fill && scrolls}
        labelledBy={id}
        className="flex min-w-0 flex-col gap-2"
        plainClassName={cn(
          "flex min-w-0 flex-col gap-2",
          fill && "min-h-0 flex-1",
        )}
      >
        {children}
      </FitPanel>
    </section>
  );
}
