import { lazy } from "react";
import { Navigate, type RouteObject } from "react-router";

import { AppShell } from "@/app/layouts/app-shell";
import { NotFoundPage } from "@/components/blocks/not-found-page";
import {
  PublicOnly,
  RequireAdmin,
  RequireAuth,
} from "@/features/auth/components/guards";
import { RequireSetup } from "@/features/onboarding/components/require-setup";
import { MovedTo } from "@/app/moved-to";
import { PageFailed } from "@/app/page-failed";
import { RootLayout } from "@/app/root-layout";

// Each page is its own chunk, loaded the first time its route opens (web/ARCHITECTURE.md).
const SiteProfileRunPage = lazy(() =>
  import("@/features/apply/pages/site-profile-run-page").then((m) => ({
    default: m.SiteProfileRunPage,
  })),
);
const AccountPage = lazy(() =>
  import("@/features/account/pages/account-page").then((m) => ({
    default: m.AccountPage,
  })),
);
const AdminAgentPage = lazy(() =>
  import("@/features/admin/pages/agent-page").then((m) => ({
    default: m.AdminAgentPage,
  })),
);
const AdminAgentsPage = lazy(() =>
  import("@/features/admin/pages/agents-page").then((m) => ({
    default: m.AdminAgentsPage,
  })),
);
const AdminUsersPage = lazy(() =>
  import("@/features/admin/pages/users-page").then((m) => ({
    default: m.AdminUsersPage,
  })),
);
const ActivityPage = lazy(() =>
  import("@/features/agents/pages/activity-page").then((m) => ({
    default: m.ActivityPage,
  })),
);
const WorkflowRunPage = lazy(() =>
  import("@/features/agents/pages/workflow-run-page").then((m) => ({
    default: m.WorkflowRunPage,
  })),
);
const RunRedirect = lazy(() =>
  import("@/features/agents/pages/run-redirect").then((m) => ({
    default: m.RunRedirect,
  })),
);
const QueuePage = lazy(() =>
  import("@/features/apply/pages/queue-page").then((m) => ({
    default: m.QueuePage,
  })),
);
const ApplicationsSettingsPage = lazy(() =>
  import("@/features/apply/pages/settings-page").then((m) => ({
    default: m.ApplicationsSettingsPage,
  })),
);
const SearchSettingsPage = lazy(() =>
  import("@/features/profile/pages/search-settings-page").then((m) => ({
    default: m.SearchSettingsPage,
  })),
);
const LinkPage = lazy(() =>
  import("@/features/auth/pages/link-page").then((m) => ({
    default: m.LinkPage,
  })),
);
const LoginPage = lazy(() =>
  import("@/features/auth/pages/login-page").then((m) => ({
    default: m.LoginPage,
  })),
);
const HomePage = lazy(() =>
  import("@/features/public/pages/home-page").then((m) => ({
    default: m.HomePage,
  })),
);
const PrivacyPage = lazy(() =>
  import("@/features/public/pages/privacy-page").then((m) => ({
    default: m.PrivacyPage,
  })),
);
const TermsPage = lazy(() =>
  import("@/features/public/pages/terms-page").then((m) => ({
    default: m.TermsPage,
  })),
);
const PostingDocumentPage = lazy(() =>
  import("@/features/documents/pages/posting-document-page").then((m) => ({
    default: m.PostingDocumentPage,
  })),
);
const InterviewPrepPage = lazy(() =>
  import("@/features/documents/pages/interview-prep-page").then((m) => ({
    default: m.InterviewPrepPage,
  })),
);
const TemplatesPage = lazy(() =>
  import("@/features/documents/pages/templates-page").then((m) => ({
    default: m.TemplatesPage,
  })),
);
const FillPage = lazy(() =>
  import("@/features/ingestion/pages/fill-page").then((m) => ({
    default: m.FillPage,
  })),
);
const JobDetailPage = lazy(() =>
  import("@/features/jobs/pages/job-detail-page").then((m) => ({
    default: m.JobDetailPage,
  })),
);
const JobsPage = lazy(() =>
  import("@/features/jobs/pages/jobs-page").then((m) => ({
    default: m.JobsPage,
  })),
);
const JobsMapPage = lazy(() =>
  import("@/features/jobs/pages/jobs-map-page").then((m) => ({
    default: m.JobsMapPage,
  })),
);
const InsightsPage = lazy(() =>
  import("@/features/jobs/pages/insights-page").then((m) => ({
    default: m.InsightsPage,
  })),
);
const DeckPage = lazy(() =>
  import("@/features/opportunities/pages/deck-page").then((m) => ({
    default: m.DeckPage,
  })),
);
const WelcomePage = lazy(() =>
  import("@/features/onboarding/pages/welcome-page").then((m) => ({
    default: m.WelcomePage,
  })),
);
const OverviewPage = lazy(() =>
  import("@/features/overview/pages/overview-page").then((m) => ({
    default: m.OverviewPage,
  })),
);
const ProfilePage = lazy(() =>
  import("@/features/profile/pages/profile-page").then((m) => ({
    default: m.ProfilePage,
  })),
);
const CvPage = lazy(() =>
  import("@/features/profile/pages/cv-page").then((m) => ({
    default: m.CvPage,
  })),
);

/**
 * Every route of the app. Public: /, /privacy, /terms, /login, /invite/:token, /reset/:token.
 * Everything else sits behind RequireAuth, so an unknown path asks for a session before it says
 * "not found". /privacy and /terms make no api call at all; / checks the session once, to send a
 * signed in visitor to /overview, the home after sign in. Settings holds Search, Applying, Account
 * and Admin as tabs; /account, the former address of Account, still leads there.
 * The shared providers and the scroll position are RootLayout's (root-layout.tsx). A page that
 * fails to render, or whose code cannot be loaded, is replaced by PageFailed (page-failed.tsx).
 * RequireSetup holds a person who must finish the wizard on /welcome, which has its own frame
 * outside the shell: nothing leads out of it but Sign out.
 */
export const routes: RouteObject[] = [
  {
    element: <RootLayout />,
    errorElement: <PageFailed />,
    children: [
      { path: "/", element: <HomePage /> },
      { path: "/privacy", element: <PrivacyPage /> },
      { path: "/terms", element: <TermsPage /> },
      {
        path: "/login",
        element: (
          <PublicOnly>
            <LoginPage />
          </PublicOnly>
        ),
      },
      { path: "/invite/:token", element: <LinkPage mode="invite" /> },
      { path: "/reset/:token", element: <LinkPage mode="reset" /> },
      {
        element: (
          <RequireAuth>
            <RequireSetup />
          </RequireAuth>
        ),
        children: [
          { path: "welcome", element: <WelcomePage /> },
          {
            element: <AppShell />,
            children: [
              { path: "overview", element: <OverviewPage /> },
              { path: "jobs", element: <JobsPage /> },
              { path: "jobs/map", element: <JobsMapPage /> },
              { path: "jobs/insights", element: <InsightsPage /> },
              { path: "jobs/:id", element: <JobDetailPage /> },
              {
                path: "jobs/:id/documents/:kind",
                element: <PostingDocumentPage />,
              },
              { path: "jobs/:id/interview", element: <InterviewPrepPage /> },
              { path: "discover", element: <DeckPage /> },
              { path: "documents/templates", element: <TemplatesPage /> },
              { path: "site-profiles/:id", element: <SiteProfileRunPage /> },
              // Settings: one page, a tab per view (components/shared/profile/settings-frame.tsx).
              {
                path: "settings",
                element: <Navigate to="/settings/search" replace />,
              },
              { path: "settings/account", element: <AccountPage /> },
              { path: "account", element: <MovedTo to="/settings/account" /> },
              { path: "profile", element: <ProfilePage /> },
              // The tabs of the profile page (features/profile/helpers/anchors.ts).
              { path: "profile/experience", element: <ProfilePage /> },
              { path: "profile/about", element: <ProfilePage /> },
              { path: "profile/contact", element: <ProfilePage /> },
              {
                path: "profile/matching",
                element: <Navigate to="/profile/about#about-skills" replace />,
              },
              {
                path: "profile/cv",
                element: <Navigate to="/profile#your-cv" replace />,
              },
              { path: "profile/cv/:id", element: <CvPage /> },
              { path: "profile/fill", element: <FillPage /> },
              { path: "activity", element: <ActivityPage /> },
              { path: "activity/runs/:id", element: <WorkflowRunPage /> },
              { path: "activity/:workflow", element: <ActivityPage /> },
              { path: "runs", element: <Navigate to="/activity" replace /> },
              { path: "runs/:id", element: <RunRedirect /> },
              { path: "applications", element: <QueuePage /> },
              { path: "settings/search", element: <SearchSettingsPage /> },
              {
                path: "settings/applications",
                element: <ApplicationsSettingsPage />,
              },
              {
                path: "admin/users",
                element: (
                  <RequireAdmin>
                    <AdminUsersPage />
                  </RequireAdmin>
                ),
              },
              {
                path: "admin/agents",
                element: (
                  <RequireAdmin>
                    <AdminAgentsPage />
                  </RequireAdmin>
                ),
              },
              {
                path: "admin/agents/:name",
                element: (
                  <RequireAdmin>
                    <AdminAgentPage />
                  </RequireAdmin>
                ),
              },
              { path: "*", element: <NotFoundPage /> },
            ],
          },
        ],
      },
    ],
  },
];
