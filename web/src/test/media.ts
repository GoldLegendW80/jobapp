import { vi } from "vitest";

import { PHONE_QUERY } from "@/hooks/use-media-query";

/**
 * Make `window.matchMedia` answer as a phone does (narrower than `sm`): the phone query matches,
 * every other query does not. jsdom has no layout, so without this every test is a wide screen.
 * The spy is restored after the test (vitest `restoreMocks`).
 */
export function phoneScreen() {
  screenMatching([PHONE_QUERY]);
}

/** Make `window.matchMedia` match `queries` alone (`(max-width: 1023px)`: a tablet, wider than a phone). */
export function screenMatching(queries: string[]) {
  vi.spyOn(window, "matchMedia").mockImplementation(
    (query: string) =>
      ({
        matches: queries.includes(query),
        media: query,
        onchange: null,
        addListener: () => {},
        removeListener: () => {},
        addEventListener: () => {},
        removeEventListener: () => {},
        dispatchEvent: () => false,
      }) as MediaQueryList,
  );
}
