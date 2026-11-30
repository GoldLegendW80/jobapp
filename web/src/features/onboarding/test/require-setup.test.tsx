import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";

import { admin, fakeSession, member } from "@/test/auth";
import { fakeProfile } from "@/test/profile";
import { renderApp } from "@/test/render";
import { onboardingDone, server } from "@/test/server";

import type { OnboardingState } from "../api/onboarding-api";
import { mustFinish, welcomeFrom } from "../helpers/setup";

/** A member who just signed up: an empty profile, nothing passed, nothing finished. */
const fresh: OnboardingState = {
  completed_at: null,
  dismissed_at: null,
  profile_empty: true,
  done: [],
  passed: [],
  steps_left: ["profile", "looking", "where", "work"],
  open_wizard: true,
  show_card: true,
};

function fakeState(state: OnboardingState) {
  const asked = { count: 0 };
  server.use(
    http.get("*/api/opportunities/onboarding", () => {
      asked.count += 1;
      return HttpResponse.json(state);
    }),
    // A credential is saved: the wizard opens past Model access, on Your profile.
    http.get("*/api/me/model-credential", () =>
      HttpResponse.json({
        kind: "anthropic_api_key",
        last4: "WXyz",
        verified_at: "2026-11-30T08:00:00Z",
        updated_at: "2026-11-30T08:00:00Z",
      }),
    ),
  );
  return asked;
}

const welcome = () =>
  screen.findByRole("heading", { level: 1, name: "Welcome" });

describe("who must finish the wizard", () => {
  it("holds a member in the wizard, never an admin, never once it is finished", () => {
    expect(mustFinish("member", fresh)).toBe(true);
    expect(mustFinish("admin", fresh)).toBe(false);
    expect(
      mustFinish("member", { ...fresh, completed_at: "2026-11-30T08:00:00Z" }),
    ).toBe(false);
    // put off before 2026-11-30: it no longer lets anyone out
    expect(
      mustFinish("member", { ...fresh, dismissed_at: "2026-11-01T08:00:00Z" }),
    ).toBe(true);
    // started, the profile since filled by the wizard itself
    expect(
      mustFinish("member", {
        ...fresh,
        profile_empty: false,
        passed: ["profile"],
      }),
    ).toBe(true);
    // a profile filled before the wizard existed, never in it
    expect(mustFinish("member", { ...fresh, profile_empty: false })).toBe(
      false,
    );
  });

  it("keeps the page asked for in next, except the home page", () => {
    const at = (pathname: string, search = "", hash = "") =>
      welcomeFrom({ pathname, search, hash });
    expect(at("/overview")).toBe("/welcome");
    expect(at("/")).toBe("/welcome");
    expect(at("/jobs")).toBe("/welcome?next=%2Fjobs");
    expect(at("/jobs/p1", "?tab=letter", "#top")).toBe(
      "/welcome?next=%2Fjobs%2Fp1%3Ftab%3Dletter%23top",
    );
  });
});

describe("the route guard", () => {
  it.each([
    ["/overview", "/welcome"],
    ["/jobs", "/welcome?next=%2Fjobs"],
    ["/discover", "/welcome?next=%2Fdiscover"],
    ["/applications?tab=sent", "/welcome?next=%2Fapplications%3Ftab%3Dsent"],
    ["/jobs/p1", "/welcome?next=%2Fjobs%2Fp1"],
    ["/profile/cv/c1", "/welcome?next=%2Fprofile%2Fcv%2Fc1"],
    ["/account", "/welcome?next=%2Faccount"],
    ["/activity", "/welcome?next=%2Factivity"],
    ["/settings/search", "/welcome?next=%2Fsettings%2Fsearch"],
    ["/no-such-page", "/welcome?next=%2Fno-such-page"],
  ])(
    "sends a member who must finish from %s to the wizard",
    async (from, to) => {
      fakeSession(member);
      fakeProfile(null);
      fakeState(fresh);
      const app = renderApp(from);
      await welcome();
      expect(app.location()).toBe(to);
      expect(document.documentElement.dataset.onboarding).toBe("welcome");
      // the shell never showed: no navigation of the app
      expect(screen.queryByRole("navigation", { name: "Main" })).toBeNull();
    },
  );

  it("sends a member back from every page while the wizard is not finished", async () => {
    fakeSession(member);
    fakeProfile(null);
    fakeState({ ...fresh, profile_empty: false, passed: ["profile"] });
    const app = renderApp("/welcome");
    await welcome();
    await app.router.navigate("/discover");
    await waitFor(() => {
      expect(app.location()).toBe("/welcome?next=%2Fdiscover");
    });
    await app.router.navigate("/overview");
    await waitFor(() => {
      expect(app.location()).toBe("/welcome");
    });
  });

  it("shows nothing of the page asked for while it reads the state", async () => {
    fakeSession(member);
    fakeProfile(null);
    let release: () => void = () => {};
    const answered = new Promise<void>((resolve) => {
      release = resolve;
    });
    server.use(
      http.get("*/api/opportunities/onboarding", async () => {
        await answered;
        return HttpResponse.json(onboardingDone);
      }),
    );
    renderApp("/jobs");
    await screen.findByRole("status");
    expect(
      screen.queryByRole("heading", { level: 1, name: "Jobs" }),
    ).toBeNull();
    expect(screen.queryByRole("navigation", { name: "Main" })).toBeNull();
    release();
    // The Jobs page's chunk is the largest the tests load.
    await screen.findByRole(
      "heading",
      { level: 1, name: "Jobs" },
      { timeout: 10_000 },
    );
  }, 15_000);

  it("opens nothing when the state cannot be read, and Retry reads it again", async () => {
    fakeSession(member);
    fakeProfile(null);
    let fail = true;
    server.use(
      http.get("*/api/opportunities/onboarding", () =>
        fail
          ? HttpResponse.json(
              { detail: "Internal Server Error" },
              { status: 500 },
            )
          : HttpResponse.json(onboardingDone),
      ),
    );
    const user = userEvent.setup();
    const app = renderApp("/jobs?q=data");
    const retry = await screen.findByRole("button", { name: /Retry/ });
    expect(
      screen.queryByRole("heading", { level: 1, name: "Jobs" }),
    ).toBeNull();
    fail = false;
    await user.click(retry);
    await screen.findByRole("heading", { level: 1, name: "Jobs" });
    expect(app.location()).toBe("/jobs?q=data");
  });

  it.each([
    ["an admin", admin, fresh],
    ["a member who finished", member, onboardingDone],
    [
      "a member whose profile was filled before the wizard",
      member,
      { ...fresh, profile_empty: false, open_wizard: false },
    ],
  ])("lets %s go anywhere", async (_, person, state) => {
    fakeSession(person);
    const asked = fakeState(state);
    const app = renderApp("/applications?tab=sent");
    await screen.findByRole("heading", { level: 1, name: "Applications" });
    expect(app.location()).toBe("/applications?tab=sent");
    expect(document.documentElement.dataset.onboarding).toBe("stay");
    if (person === admin) expect(asked.count).toBe(0);
  });

  it("offers Finish setting up to a member it does not hold", async () => {
    fakeSession(member);
    fakeState({ ...fresh, profile_empty: false, open_wizard: false });
    renderApp("/jobs");
    const card = await screen.findByRole("region", {
      name: "Finish setting up",
    });
    expect(
      within(card).getByRole("link", { name: "Continue setup" }),
    ).toHaveAttribute("href", "/welcome");
  });

  it.each(["/privacy", "/terms"])(
    "leaves the public page %s open to a member who must finish",
    async (path) => {
      fakeSession(member);
      fakeState(fresh);
      const app = renderApp(path);
      await screen.findByRole("heading", { level: 1 });
      expect(app.location()).toBe(path);
    },
  );
});

describe("the wizard's frame", () => {
  it("has no link out of the wizard, and Sign out works", async () => {
    const session = fakeSession(member);
    fakeProfile(null);
    fakeState(fresh);
    server.use(
      http.post("*/api/auth/logout", () => {
        session.user = null;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const user = userEvent.setup();
    const app = renderApp("/welcome?step=profile");
    await welcome();
    await screen.findByText(/Step 2 of 10/);
    expect(screen.queryAllByRole("link")).toEqual([]);
    expect(screen.queryByRole("button", { name: "Skip for now" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Sign out" }));
    expect(
      await screen.findByRole("heading", { name: "Sign in" }),
    ).toBeInTheDocument();
    expect(app.location()).toBe("/login");
  });
});
