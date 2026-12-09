import { useEffect } from "react";
import { Navigate, Outlet, useLocation } from "react-router";

import { PageLoading, PageUnavailable } from "@/components/blocks/page-status";
import { useMe } from "@/features/auth/api/use-me";

import { useOnboarding } from "../api/use-onboarding";
import { isWelcome, mustFinish, welcomeFrom } from "../helpers/setup";

/**
 * Beside RequireAuth, around every signed in page and the wizard: a person who must finish the
 * wizard (helpers/setup.ts, `mustFinish`) is sent to /welcome from any other page, deep links
 * kept in `?next=`, until the wizard ends. The api refuses nothing new: this is the web's own
 * rule. While the state loads nothing shows but the loading page; a first read that fails says so,
 * with Retry, and opens nothing.
 */
export function RequireSetup() {
  const me = useMe();
  const role = me.data?.role;
  const location = useLocation();
  const state = useOnboarding({ enabled: role === "member" });
  const held =
    role !== undefined && state.data !== undefined
      ? mustFinish(role, state.data)
      : null;
  useEffect(() => {
    if (role === "admin") marker("stay");
    else if (held !== null) marker(held ? "welcome" : "stay");
  }, [role, held]);
  useEffect(
    () => () => {
      delete document.documentElement.dataset.onboarding;
    },
    [],
  );
  if (role !== "member") return <Outlet />;
  if (held === null) {
    if (state.isError)
      return (
        <PageUnavailable
          error={state.error}
          onRetry={() => void state.refetch()}
          retrying={state.isFetching}
        />
      );
    return <PageLoading />;
  }
  if (held && !isWelcome(location.pathname))
    return <Navigate to={welcomeFrom(location)} replace />;
  return <Outlet />;
}

/**
 * What the guard decided, on the root element (`data-onboarding`): "welcome" while the person
 * must finish the wizard, "stay" otherwise. The journeys read it instead of waiting on a clock.
 */
function marker(decision: "welcome" | "stay"): void {
  document.documentElement.dataset.onboarding = decision;
}
