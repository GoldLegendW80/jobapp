/** The person's theme: the system's, or pinned light or dark on <html data-theme> (index.css). */
export type Theme = "system" | "light" | "dark";

const KEY = "jobapp.theme";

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
  if (theme !== "system") document.documentElement.dataset.theme = theme;
}
