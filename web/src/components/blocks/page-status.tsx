import {
  RotateCw,
  ServerCrash,
  TriangleAlert,
  WifiOff,
  type LucideIcon,
} from "lucide-react";
import { useEffect, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import {
  Empty,
  EmptyContent,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "@/components/ui/empty";
import { Spinner } from "@/components/ui/spinner";
import { useOnline } from "@/hooks/use-pwa";
import { describeError } from "@/lib/api";

/**
 * Shown while the session is being checked. The spinner fades in only after a short delay, so a
 * fast answer never flashes a loading screen before the page.
 */
export function PageLoading({ label = "Loading" }: { label?: string }) {
  return (
    <div
      role="status"
      aria-live="polite"
      className="grid min-h-dvh place-items-center px-4"
    >
      <span className="delayed-appear flex items-center gap-2 text-sm text-muted-foreground">
        <Spinner aria-hidden="true" role={undefined} />
        {label}
      </span>
    </div>
  );
}

/** The session check itself failed (server down, timeout, no network): say so and offer a retry,
 * made by itself once when the network is back. */
export function PageUnavailable({
  error,
  onRetry,
  retrying,
}: {
  error: unknown;
  onRetry: () => void;
  retrying: boolean;
}) {
  const online = useOnline();
  useEffect(() => {
    window.addEventListener("online", onRetry);
    return () => {
      window.removeEventListener("online", onRetry);
    };
  }, [onRetry]);
  return (
    <PageStatus
      icon={online ? ServerCrash : WifiOff}
      title={online ? "jobapp cannot reach its server" : "You are offline"}
      description={
        online
          ? describeError(error)
          : "Your jobs and applications need a connection. This page opens by itself when you are back online."
      }
    >
      <Button
        variant="outline"
        onClick={onRetry}
        disabled={retrying}
        aria-busy={retrying}
      >
        {retrying ? (
          <Spinner aria-hidden="true" role={undefined} />
        ) : (
          <RotateCw aria-hidden="true" />
        )}
        Retry
      </Button>
    </PageStatus>
  );
}

/** A page that failed while it was drawn, or whose code could not be loaded (`missing`): say so
 * and offer a reload. It needs none of the app's providers, which are gone with the page. */
export function PageBroken({
  missing,
  onReload,
}: {
  missing: boolean;
  onReload: () => void;
}) {
  return (
    <PageStatus
      icon={TriangleAlert}
      title="This page could not be opened"
      description={
        missing
          ? "A part of jobapp could not be loaded. Check your connection, then reload the page."
          : "Something went wrong in jobapp. Reload the page to try again."
      }
    >
      <Button variant="outline" onClick={onReload}>
        <RotateCw aria-hidden="true" />
        Reload
      </Button>
    </PageStatus>
  );
}

/** One message in the middle of an empty window, with its action. */
function PageStatus({
  icon: Icon,
  title,
  description,
  children,
}: {
  icon: LucideIcon;
  title: string;
  description: string;
  children: ReactNode;
}) {
  return (
    <div className="grid min-h-dvh place-items-center px-4">
      <main className="w-full max-w-sm">
        <Empty className="gap-4 p-0 md:p-0">
          <EmptyHeader className="gap-4">
            <EmptyMedia className="mb-0">
              <Icon
                aria-hidden="true"
                className="size-8 text-muted-foreground"
              />
            </EmptyMedia>
            <EmptyTitle className="text-xl font-semibold">
              <h1>{title}</h1>
            </EmptyTitle>
            <EmptyDescription role="alert">{description}</EmptyDescription>
          </EmptyHeader>
          <EmptyContent>{children}</EmptyContent>
        </Empty>
      </main>
    </div>
  );
}
