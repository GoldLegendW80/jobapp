import { useEffect, useState } from "react";
import { useRouteError } from "react-router";

import { PageBroken, PageLoading } from "@/components/blocks/page-status";
import { isMissingChunk, mayReload, reloadOnce } from "@/lib/pwa";

function reloadWindow(): void {
  window.location.reload();
}

/**
 * In place of a page that failed to render. A page left open across deploys can ask for code the
 * server no longer has: it reloads by itself, at the address the person went to, once a minute at
 * most and not offline. Any other failure is said, and the person reloads.
 */
export function PageFailed({ reload = reloadWindow }: { reload?: () => void }) {
  const missing = isMissingChunk(useRouteError());
  const [reloads] = useState(() => missing && mayReload());
  useEffect(() => {
    if (reloads) reloadOnce(reload);
  }, [reloads, reload]);
  if (reloads) return <PageLoading />;
  return <PageBroken missing={missing} onReload={reload} />;
}
