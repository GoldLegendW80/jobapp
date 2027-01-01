import { useSyncExternalStore } from "react";

import { pushPermission } from "@/lib/push";

// Changed in the browser's own settings: the person comes back to the page afterwards.
function onReturn(listener: () => void): () => void {
  window.addEventListener("focus", listener);
  document.addEventListener("visibilitychange", listener);
  return () => {
    window.removeEventListener("focus", listener);
    document.removeEventListener("visibilitychange", listener);
  };
}

/** Whether this browser lets the app notify: asked ("default"), yes or no. */
export function usePushPermission(): NotificationPermission {
  return useSyncExternalStore(onReturn, pushPermission);
}
