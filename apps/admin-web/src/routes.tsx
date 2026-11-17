import { lazy } from "react";
import type { RouteObject } from "react-router";

import { RequireAuth } from "./auth/RequireAuth";
import { AppLayout } from "./layout/AppLayout";
import { RouteError } from "./pages/RouteError";

// Route-level code splitting keeps the first load small.
const LoginPage = lazy(() => import("./pages/LoginPage"));
const OverviewPage = lazy(() => import("./pages/OverviewPage"));
const UsersPage = lazy(() => import("./pages/users/UsersPage"));
const TagsPage = lazy(() => import("./pages/tags/TagsPage"));
const AlertsPage = lazy(() => import("./pages/alerts/AlertsPage"));
const ConsolesPage = lazy(() => import("./pages/consoles/ConsolesPage"));
const ConsoleDetailPage = lazy(() => import("./pages/consoles/ConsoleDetailPage"));
const VisitsPage = lazy(() => import("./pages/visits/VisitsPage"));
const HospitalsPage = lazy(() => import("./pages/hospitals/HospitalsPage"));
const ImportPage = lazy(() => import("./pages/hospitals/ImportPage"));
const SettingsPage = lazy(() => import("./pages/settings/SettingsPage"));
const HelpPage = lazy(() => import("./pages/help/HelpPage"));
const NotFoundPage = lazy(() => import("./pages/NotFoundPage"));

export const routes: RouteObject[] = [
  {
    // Pathless parent: one error boundary for every page (failed page downloads, crashes).
    errorElement: <RouteError />,
    children: [
      { path: "/login", element: <LoginPage /> },
      {
        element: (
          <RequireAuth>
            <AppLayout />
          </RequireAuth>
        ),
        children: [
          { index: true, element: <OverviewPage /> },
          {
            path: "users",
            element: (
              <RequireAuth roles={["ADMIN"]}>
                <UsersPage />
              </RequireAuth>
            ),
          },
          // Consoles and visits: admins and client viewers read; admins edit/retire consoles.
          { path: "consoles", element: <ConsolesPage /> },
          { path: "consoles/:id", element: <ConsoleDetailPage /> },
          { path: "visits", element: <VisitsPage /> },
          // Admins act on alerts; client viewers can read them.
          { path: "alerts", element: <AlertsPage /> },
          // Admins manage tags; client viewers can look them up (read-only).
          { path: "tags", element: <TagsPage /> },
          {
            path: "hospitals",
            element: (
              <RequireAuth roles={["ADMIN"]}>
                <HospitalsPage />
              </RequireAuth>
            ),
          },
          {
            path: "hospitals/import",
            element: (
              <RequireAuth roles={["ADMIN"]}>
                <ImportPage />
              </RequireAuth>
            ),
          },
          {
            path: "settings",
            element: (
              <RequireAuth roles={["ADMIN"]}>
                <SettingsPage />
              </RequireAuth>
            ),
          },
          { path: "help", element: <HelpPage /> },
          { path: "help/:guideId", element: <HelpPage /> },
          { path: "*", element: <NotFoundPage /> },
        ],
      },
    ],
  },
];
