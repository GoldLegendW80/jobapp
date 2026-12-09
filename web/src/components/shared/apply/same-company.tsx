import { Building2 } from "lucide-react";

import { cn } from "@/lib/utils";

/**
 * The person's other applications to the same company (apply A28, api/app/apply/same_company.py):
 * the api's sentences, said at the click on Apply, in the bulk Apply confirmation and on the
 * card of Applications. A fact, never a stop: nothing here holds or asks anything.
 */
export function SameCompany({
  sentences,
  className,
}: {
  sentences: readonly string[] | undefined;
  className?: string;
}) {
  if (!sentences || sentences.length === 0) return null;
  return (
    <ul
      aria-label="Your other applications to this company"
      className={cn("flex min-w-0 flex-col gap-1 text-sm", className)}
    >
      {sentences.map((sentence, index) => (
        <li
          key={`${String(index)}:${sentence}`}
          className="flex min-w-0 items-start gap-2"
        >
          <Building2
            aria-hidden="true"
            className="mt-0.5 size-4 shrink-0 text-warning"
          />
          <p className="[overflow-wrap:anywhere]">{sentence}</p>
        </li>
      ))}
    </ul>
  );
}
