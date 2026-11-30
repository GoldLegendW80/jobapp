import { ShieldCheck, Zap } from "lucide-react";
import { useId } from "react";
import { Link } from "react-router";

import { WORDING } from "@/lib/wording";
import { cn } from "@/lib/utils";

import type { Mode } from "@/features/opportunities/api/opportunities-api";
import {
  MODE_HEADLINES,
  MODE_SENTENCES,
} from "@/features/opportunities/helpers/deck/card-text";

/**
 * Right under Pass and Like: what a Like does in the mode in force, in words, before the click,
 * with the way to change the mode. In Full auto it is said in the accent: there a Like applies.
 */
export function AfterLike({ mode }: { mode: Mode }) {
  const id = useId();
  const Icon = mode === "full_auto" ? Zap : ShieldCheck;
  return (
    <section
      aria-labelledby={id}
      data-testid="deck-after-like"
      className={cn(
        "mx-auto flex w-full max-w-[26rem] items-start gap-3 rounded-xl border px-4 py-2.5 sm:py-3",
        mode === "full_auto" ? "border-brand bg-brand/15" : "bg-card",
      )}
    >
      <h2 id={id} className="sr-only">
        {WORDING.afterLike}
      </h2>
      <span
        aria-hidden="true"
        className={cn(
          "mt-0.5 hidden size-8 shrink-0 min-[400px]:flex items-center justify-center rounded-full",
          mode === "full_auto"
            ? "bg-brand text-brand-foreground"
            : "bg-secondary text-secondary-foreground",
        )}
      >
        <Icon className="size-4" />
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex flex-wrap items-baseline justify-between gap-x-3">
          <p className="text-[15px] font-semibold">{MODE_HEADLINES[mode]}</p>
          <Link
            to="/settings/applications"
            className="text-sm font-medium underline underline-offset-4 hover:text-foreground"
          >
            {WORDING.changeTheMode}
          </Link>
        </div>
        <p className="text-[13px] leading-snug text-muted-foreground sm:text-sm">
          {MODE_SENTENCES[mode]}
        </p>
      </div>
    </section>
  );
}
