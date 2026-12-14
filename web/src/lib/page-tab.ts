import type { ReactNode } from "react";

export interface PageTab {
  /** The address the tab opens, query included (List and Map keep the filters). */
  to: string;
  label: ReactNode;
  /** The path the tab is current on; `to` without its query when left out. */
  path?: string;
  /** Current anywhere under this path too, when the tab opens one page of a wider area. */
  section?: string;
}

export const pathOf = (tab: PageTab): string =>
  tab.path ?? tab.to.replace(/\?.*$/, "");

const isUnder = (tab: PageTab, pathname: string): boolean =>
  tab.section !== undefined &&
  (pathname === tab.section || pathname.startsWith(`${tab.section}/`));

/** The open tab at `pathname`: the one at that path, else the one whose section holds it, else the first. */
export function openTab<T extends PageTab>(
  tabs: readonly T[],
  pathname: string,
): T | undefined {
  return (
    tabs.find((tab) => pathOf(tab) === pathname) ??
    tabs.find((tab) => isUnder(tab, pathname)) ??
    tabs[0]
  );
}
