import { Button, Result } from "antd";
import { useEffect, useState } from "react";

import { useGeo } from "@geo/react-session";

/**
 * The session couldn't be checked because the API is unreachable. The browser may still hold a
 * valid session, so we don't show the login page; we retry on demand and when back online.
 */
export function OfflineScreen() {
  const { session } = useGeo();
  const [retrying, setRetrying] = useState(false);

  useEffect(() => {
    const onOnline = () => void session.restore();
    window.addEventListener("online", onOnline);
    return () => {
      window.removeEventListener("online", onOnline);
    };
  }, [session]);

  return (
    <div className="center-screen">
      <Result
        status="warning"
        title="Can't reach the server"
        subTitle="Check your network connection. You don't need to sign in again; the dashboard continues automatically when the connection is back."
        extra={
          <Button
            type="primary"
            loading={retrying}
            onClick={() => {
              setRetrying(true);
              void session.restore().finally(() => {
                setRetrying(false);
              });
            }}
          >
            Try again
          </Button>
        }
      />
    </div>
  );
}
