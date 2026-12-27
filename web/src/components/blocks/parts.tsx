import {
  createContext,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { useLocation } from "react-router";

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
 * when a field in it turns invalid while the open part has none (the field then takes the focus).
 * Until one of those or the person picks a part, the first part of the current list is open. A
 * phone shows every part, one under the other, as before.
 */
export function Parts({
  label,
  parts,
  opens,
  children,
}: {
  /** The list's accessible name, "Search settings parts". */
  label: string;
  parts: readonly PartItem[];
  /** The part open at first instead of the first one, read once (a return from Google). */
  opens?: string;
  children: ReactNode;
}) {
  const [chosen, setChosen] = useState<string | null>(opens ?? null);
  const detail = useRef<HTMLDivElement>(null);
  const focusNext = useRef<Element | null>(null);
  const { hash } = useLocation();
  const current =
    chosen !== null && parts.some((part) => part.id === chosen)
      ? chosen
      : (parts[0]?.id ?? "");

  useEffect(() => {
    const root = detail.current;
    const target = decodeURIComponent(hash.slice(1));
    if (!root || !target) return;
    const openTarget = () => {
      const found = partOf(document.getElementById(target));
      if (found) setChosen(found);
      return found !== null;
    };
    if (openTarget()) return;
    // The element may come with data still loading.
    const watch = new MutationObserver(() => {
      if (openTarget()) watch.disconnect();
    });
    watch.observe(root, { subtree: true, childList: true });
    return () => {
      watch.disconnect();
    };
  }, [hash]);

  useEffect(() => {
    const root = detail.current;
    if (!root) return;
    const watch = new MutationObserver((records) => {
      const turned = records
        .map((record) => record.target)
        .filter(
          (node): node is Element =>
            node instanceof Element &&
            node.getAttribute("aria-invalid") === "true",
        );
      const shown = root.dataset.open;
      const showsOne = [...root.querySelectorAll('[aria-invalid="true"]')].some(
        (element) => partOf(element) === shown,
      );
      const field = turned[0];
      const next = field ? partOf(field) : null;
      if (showsOne || !field || !next || next === shown) return;
      focusNext.current = field;
      setChosen(next);
    });
    watch.observe(root, {
      subtree: true,
      attributeFilter: ["aria-invalid"],
    });
    return () => {
      watch.disconnect();
    };
  }, []);

  // A refused save focused the field while its part was hidden; give it the focus once shown.
  useEffect(() => {
    const field = focusNext.current;
    focusNext.current = null;
    if (field instanceof HTMLElement) field.focus();
  }, [current]);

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
                    setChosen(part.id);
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
      <div
        ref={detail}
        data-open={current}
        className="flex min-w-0 flex-col sm:min-h-0 sm:flex-1"
      >
        <FitPanel
          label={parts.find((part) => part.id === current)?.label ?? label}
          className="flex flex-col gap-4"
          plainClassName="flex flex-col gap-4"
        >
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

/**
 * What `Parts` holds outside any one part, such as the save bar of a form that spans parts: shown
 * while one of `parts` is open or while `always` (an unsaved edit), and always on a phone.
 */
export function WithParts({
  parts,
  always = false,
  children,
}: {
  parts: readonly string[];
  always?: boolean;
  children: ReactNode;
}) {
  const open = useContext(OpenPart);
  const shown = always || (open !== null && parts.includes(open));
  // `contents` keeps a sticky child's range the parent's, not this wrapper's.
  return (
    <div className={cn("contents", !shown && "sm:hidden")}>{children}</div>
  );
}
