/** The person's theme: the system's, or pinned light or dark on <html data-theme> (index.css). */
export type Theme = "system" | "light" | "dark";

const KEY = "jobapp.theme";

/** The panel's ground in each theme (--background of index.css). */
const GROUND = { light: "#ffffff", dark: "#1e1e21" } as const;

/**
 * A phone's status bar takes the panel's colour: index.html has one theme-color per system theme
 * (`data-panel`), and a pinned theme gives both its own. On a wide screen it stays the frame's.
 */
function paintStatusBar(theme: Theme): void {
  for (const meta of document.querySelectorAll<HTMLMetaElement>(
    'meta[name="theme-color"][data-panel]',
  )) {
    const system = meta.dataset.panel === "dark" ? "dark" : "light";
    meta.content = GROUND[theme === "system" ? system : theme];
  }
}

export function storedTheme(): Theme {
  try {
    const value = window.localStorage.getItem(KEY);
    return value === "light" || value === "dark" ? value : "system";
  } catch {
    return "system";
  }
}

/** Pins `theme` on the page and keeps it for the next visit; "system" follows the system again. */
export function applyTheme(theme: Theme): void {
  const root = document.documentElement;
  if (theme === "system") root.removeAttribute("data-theme");
  else root.dataset.theme = theme;
  paintStatusBar(theme);
  try {
    if (theme === "system") window.localStorage.removeItem(KEY);
    else window.localStorage.setItem(KEY, theme);
  } catch {
    // A browser that keeps nothing (private mode) still switches for this visit.
  }
}

/** At start, a theme the person pinned; nothing otherwise, so Storybook's toolbar keeps its own. */
export function restoreTheme(): void {
  const theme = storedTheme();
  if (theme === "system") return;
  document.documentElement.dataset.theme = theme;
  paintStatusBar(theme);
}
