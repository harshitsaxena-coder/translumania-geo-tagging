import { isChunkLoadError } from "@geo/ui";
import { Button, Result } from "antd";
import { useRouteError } from "react-router";

/** Route error boundary: replaces React Router's developer error page. */
export function RouteError() {
  const error = useRouteError();
  const offline = typeof navigator !== "undefined" && !navigator.onLine;
  const chunk = isChunkLoadError(error);

  return (
    <div className="center-screen" role="alert">
      <Result
        status={offline || chunk ? "info" : "error"}
        title={offline ? "No connection" : chunk ? "Update available" : "Something went wrong"}
        subTitle={
          offline
            ? "This page couldn't load because you're offline. Reload when the connection is back."
            : chunk
              ? "A new version of the dashboard was released. Reload to continue."
              : "The dashboard hit an unexpected problem. Reload to try again."
        }
        extra={
          <Button
            type="primary"
            onClick={() => {
              window.location.reload();
            }}
          >
            Reload
          </Button>
        }
      />
    </div>
  );
}
