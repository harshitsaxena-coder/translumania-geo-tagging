import { roleApp, type Role } from "@geo/ui";
import { Button, Result, Spin } from "antd";
import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router";

import { useGeo, useSession } from "@geo/react-session";

import { OfflineScreen } from "./OfflineScreen";

interface Props {
  children: ReactNode;
  /** Restrict to specific roles (default: any admin-app role). */
  roles?: readonly Role[];
}

export function RequireAuth({ children, roles }: Props) {
  const session = useSession();
  const { session: actions } = useGeo();
  const location = useLocation();

  if (session.status === "unknown") {
    return (
      <div className="center-screen" role="status" aria-live="polite">
        <Spin size="large" />
      </div>
    );
  }
  if (session.status === "offline") return <OfflineScreen />;
  if (session.status === "signed-out") {
    return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  }
  const role = session.user.role;
  if (roleApp[role] !== "admin") {
    return (
      <div className="center-screen">
        <Result
          status="info"
          title="This account uses the field app"
          subTitle="Sales and service engineer accounts sign in on the mobile field app by tapping an NFC tag."
          extra={<Button onClick={() => void actions.logout()}>Sign out</Button>}
        />
      </div>
    );
  }
  if (roles && !roles.includes(role)) {
    return (
      <Result
        status="403"
        title="No access"
        subTitle="You do not have permission to view this page."
      />
    );
  }
  return children;
}
