import {
  createContext,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { FitPanel } from "@/components/blocks/fit-panel";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export interface PartItem {
  id: string;
  label: string;
  /** One line on what the part holds, shown beside its name from `lg` up. */
  description?: string;
}

const OpenPart = createContext<string | null>(null);

function partOf(element: Element | null): string | null {
  return element?.closest<HTMLElement>("[data-part]")?.dataset.part ?? null;
}

/**
 * A long page split into parts, as a list and its detail: the parts' names on the left (on top
 * below `lg`), the open part on the right, in a panel that scrolls inside itself when it is
 * taller than the screen. Every part stays mounted, so drafts, save bars and forms that span parts
 * keep working; a hidden part opens by itself when the address's hash names an element in it or
 * when a field in it turns invalid while the open part has none. A phone shows every part, one
 * under the other, as before.
 */
export function Parts({
  label,
  parts,
  children,
}: {
  /** The list's accessible name, "Search settings parts". */
  label: string;
  parts: readonly PartItem[];
  children: ReactNode;
}) {
  const first = parts[0]?.id ?? "";
  const [open, setOpen] = useState(first);
  const detail = useRef<HTMLDivElement>(null);
  const current = parts.some((part) => part.id === open) ? open : first;

  useEffect(() => {
    const root = detail.current;
    if (!root) return;
    let target = window.location.hash.slice(1);
    const findTarget = () => {
      if (!target) return;
      const found = partOf(document.getElementById(target));
      if (found) {
        target = "";
        setOpen(found);
      }
    };
    findTarget();
    // A field turning invalid in a hidden part (a save refused) opens it, unless the open part
    // has an invalid field of its own to show first.
    const watch = new MutationObserver((records) => {
      findTarget();
      const turned = records
        .map((record) => record.target)
        .filter(
          (node): node is Element =>
            node instanceof Element &&
            node.getAttribute("aria-invalid") === "true",
        );
      if (turned.length === 0) return;
      setOpen((shown) => {
        const showsOne = [
          ...root.querySelectorAll('[aria-invalid="true"]'),
        ].some((element) => partOf(element) === shown);
        return showsOne ? shown : (partOf(turned[0] ?? null) ?? shown);
      });
    });
    watch.observe(root, {
      subtree: true,
      childList: true,
      attributeFilter: ["aria-invalid"],
    });
    return () => {
      watch.disconnect();
    };
  }, []);

  return (
    <div className="flex min-w-0 flex-col gap-4 sm:min-h-0 sm:flex-1 lg:flex-row lg:gap-5">
      <nav
        aria-label={label}
        className="hidden shrink-0 sm:block lg:relative lg:w-56 xl:w-64"
      >
        {/* Out of the flow from lg: a long list scrolls on its own, never making the page taller. */}
        <ul className="flex flex-wrap gap-1 lg:absolute lg:inset-0 lg:flex-col lg:flex-nowrap lg:overflow-y-auto">
          {parts.map((part) => {
            const shown = part.id === current;
            return (
              <li key={part.id}>
                <Button
                  type="button"
                  variant="ghost"
                  aria-current={shown ? "true" : undefined}
                  onClick={() => {
                    setOpen(part.id);
                  }}
                  className={cn(
                    "h-auto w-full flex-col items-start gap-0.5 py-1.5 text-left whitespace-normal lg:py-2",
                    shown && "bg-muted",
                  )}
                >
                  <span
                    className={cn(
                      "font-medium",
                      !shown && "text-muted-foreground lg:text-foreground",
                    )}
                  >
                    {part.label}
                  </span>
                  {part.description ? (
                    <span className="hidden text-xs font-normal text-muted-foreground lg:block">
                      {part.description}
                    </span>
                  ) : null}
                </Button>
              </li>
            );
          })}
        </ul>
      </nav>
      <div ref={detail} className="flex min-w-0 flex-col sm:min-h-0 sm:flex-1">
        <FitPanel>
          <OpenPart.Provider value={current}>{children}</OpenPart.Provider>
        </FitPanel>
      </div>
    </div>
  );
}

/** One part of `Parts`: shown while it is open, and always on a phone. */
export function Part({
  id,
  className,
  children,
}: {
  id: string;
  /** Its own classes, after `flex flex-col gap-4`. */
  className?: string;
  children: ReactNode;
}) {
  const open = useContext(OpenPart);
  return (
    <div
      data-part={id}
      className={cn(
        "flex min-w-0 flex-col gap-4",
        open !== id && "sm:hidden",
        className,
      )}
    >
      {children}
    </div>
  );
}
