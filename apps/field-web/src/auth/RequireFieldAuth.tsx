import { roleApp } from "@geo/ui";
import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router";

import { Loading } from "../pages/Loading";
import { OfflineScreen } from "../pages/OfflineScreen";
import { useGeo, useSession } from "@geo/react-session";

/** Field-app guard. Keeps the tapped tag URL through login so the flow resumes after sign-in. */
export function RequireFieldAuth({ children }: { children: ReactNode }) {
  const session = useSession();
  const { session: actions } = useGeo();
  const location = useLocation();

  if (session.status === "unknown") return <Loading />;
  if (session.status === "offline") return <OfflineScreen />;
  if (session.status === "signed-out") {
    return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  }
  if (roleApp[session.user.role] !== "field") {
    return (
      <main className="center">
        <div className="card" style={{ maxWidth: 420 }}>
          <h2>Use the admin dashboard</h2>
          <p className="muted" style={{ marginBottom: 16 }}>
            Administrator and client viewer accounts sign in on the admin dashboard, not the field
            app.
          </p>
          <button type="button" className="btn btn-secondary" onClick={() => void actions.logout()}>
            Sign out
          </button>
        </div>
      </main>
    );
  }
  return children;
}
