import { useId, type ReactNode } from "react";

import { cn } from "@/lib/utils";

/**
 * A card with a title, an optional line under it and an optional action at its right (a link,
 * a menu, a round icon button), then its content. White with a hairline border on the panel.
 */
export function TitledCard({
  title,
  description,
  action,
  level = 2,
  className,
  children,
}: {
  title: ReactNode;
  description?: ReactNode;
  action?: ReactNode;
  /** The heading's level: 2 on a page's own sections, 3 inside a Section. */
  level?: 2 | 3;
  className?: string;
  children: ReactNode;
}) {
  const id = useId();
  const Heading = level === 3 ? "h3" : "h2";
  return (
    <section
      aria-labelledby={id}
      className={cn(
        "flex min-w-0 flex-col gap-4 rounded-xl border bg-card p-5 text-card-foreground sm:px-[1.375rem]",
        className,
      )}
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 flex-col gap-0.5">
          <Heading id={id} className="text-lg font-semibold tracking-tight">
            {title}
          </Heading>
          {description ? (
            <p className="text-sm text-muted-foreground">{description}</p>
          ) : null}
        </div>
        {action ? (
          <div className="flex shrink-0 items-center gap-2">{action}</div>
        ) : null}
      </div>
      {children}
    </section>
  );
}
