import { matchRoutes } from "react-router";

import type { User } from "@/features/auth/api/auth-api";

import type { OnboardingState } from "../api/onboarding-api";

/** The wizard's address. */
export const WELCOME = "/welcome";
/** The home page: no need to come back to it after the wizard, which ends on its own page. */
const HOME = "/jobs";

/**
 * Whether the person must finish the wizard before any other page opens (owner, 2026-11-30:
 * "l'utilisateur est obligé de le faire"): a member (an admin never is, 2026-10-20) whose wizard
 * is not finished, and who is in it: a profile still empty, or a step of the wizard already
 * passed. A member whose profile was filled before the wizard existed and who never passed a
 * step is not held (2026-10-21): the home page offers "Finish setting up" instead.
 */
export function mustFinish(
  role: User["role"],
  state: Pick<OnboardingState, "completed_at" | "profile_empty" | "passed">,
): boolean {
  return (
    role === "member" &&
    state.completed_at === null &&
    (state.profile_empty || state.passed.length > 0)
  );
}

/** The wizard's route, matched as the router matches it (any case, a trailing slash). */
export function isWelcome(pathname: string): boolean {
  return matchRoutes([{ path: WELCOME }], { pathname }) !== null;
}

/** Where a held person is sent from `location`: the wizard, with the page asked for in `?next=`. */
export function welcomeFrom(location: {
  pathname: string;
  search: string;
  hash: string;
}): string {
  if (location.pathname === HOME || location.pathname === "/") return WELCOME;
  const asked = `${location.pathname}${location.search}${location.hash}`;
  return `${WELCOME}?${new URLSearchParams({ next: asked }).toString()}`;
}
