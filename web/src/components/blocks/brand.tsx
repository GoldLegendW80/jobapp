import { BriefcaseBusiness } from "lucide-react";
import { Link } from "react-router";

import { APP_NAME } from "@/hooks/use-title";
import { cn } from "@/lib/utils";

/** The app's mark and name, a link home with `to`. Its accessible name is the app's name. Without
 * `to` it is no link: in the signed in frame the navigation's Overview is the way home. */
export function Brand({ to, className }: { to?: string; className?: string }) {
  const classes = cn(
    "flex w-fit items-center gap-2 rounded-full bg-card py-1.5 pr-4 pl-1.5 text-base font-semibold tracking-tight outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50",
    className,
  );
  const mark = (
    <>
      <span
        aria-hidden="true"
        className="flex size-8 items-center justify-center rounded-full bg-brand text-brand-foreground"
      >
        <BriefcaseBusiness className="size-4" />
      </span>
      {APP_NAME}
    </>
  );
  return to ? (
    <Link to={to} className={classes}>
      {mark}
    </Link>
  ) : (
    <span className={classes}>{mark}</span>
  );
}
