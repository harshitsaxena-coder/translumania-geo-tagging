import { lazy, type ReactNode } from "react";
import { Navigate, type RouteObject } from "react-router";

import { RequireFieldAuth } from "./auth/RequireFieldAuth";
import { RouteError } from "./pages/RouteError";

const LoginPage = lazy(() => import("./pages/LoginPage"));
const HomePage = lazy(() => import("./pages/HomePage"));
const TagPage = lazy(() => import("./pages/TagPage"));
const DeviceCheckPage = lazy(() => import("./pages/DeviceCheckPage"));
const RegisterPage = lazy(() => import("./pages/register/RegisterPage"));
const VerifyPage = lazy(() => import("./pages/verify/VerifyPage"));
const ScanPage = lazy(() => import("./pages/scan/ScanPage"));
const HelpPage = lazy(() => import("./pages/help/HelpPage"));
const CodePage = lazy(() => import("./pages/code/CodePage"));
const FitPage = lazy(() => import("./pages/fit/FitPage"));

const signedIn = (path: string, element: ReactNode): RouteObject => ({
  path,
  element: <RequireFieldAuth>{element}</RequireFieldAuth>,
});

export const routes: RouteObject[] = [
  {
    // Pathless parent: one error boundary for every screen (failed page downloads, crashes).
    errorElement: <RouteError />,
    children: [
      { path: "/login", element: <LoginPage /> },
      {
        path: "/",
        element: (
          <RequireFieldAuth>
            <HomePage />
          </RequireFieldAuth>
        ),
      },
      {
        path: "/t/:token",
        element: (
          <RequireFieldAuth>
            <TagPage />
          </RequireFieldAuth>
        ),
      },
      {
        path: "/t/:token/register",
        element: (
          <RequireFieldAuth>
            <RegisterPage />
          </RequireFieldAuth>
        ),
      },
      {
        path: "/t/:token/verify",
        element: (
          <RequireFieldAuth>
            <VerifyPage />
          </RequireFieldAuth>
        ),
      },
      signedIn("/t/:token/fit", <FitPage />),
      // Tag not working (E10-5/6): type its printed code, or register without a tag.
      signedIn("/code", <CodePage />),
      signedIn("/code/:code/register", <RegisterPage />),
      signedIn("/code/:code/verify", <VerifyPage />),
      signedIn("/register/no-tag", <RegisterPage />),
      {
        path: "/scan",
        element: (
          <RequireFieldAuth>
            <ScanPage />
          </RequireFieldAuth>
        ),
      },
      {
        path: "/check",
        element: (
          <RequireFieldAuth>
            <DeviceCheckPage />
          </RequireFieldAuth>
        ),
      },
      ...["/help", "/help/:guideId"].map((path) => ({
        path,
        element: (
          <RequireFieldAuth>
            <HelpPage />
          </RequireFieldAuth>
        ),
      })),
      { path: "*", element: <Navigate to="/" replace /> },
    ],
  },
];
