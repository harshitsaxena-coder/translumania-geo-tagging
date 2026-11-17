import { isChunkLoadError } from "@geo/ui";
import { useRouteError } from "react-router";

import { WarnIcon, WifiOffIcon } from "./common/icons";

/** Route error boundary: replaces React Router's developer error page for field users. */
export function RouteError() {
  const error = useRouteError();
  const chunk = isChunkLoadError(error);
  const offline = typeof navigator !== "undefined" && !navigator.onLine;

  return (
    <main className="center">
      <div className="card state-card" role="alert">
        <span className="state-icon">
          {offline ? <WifiOffIcon size={28} /> : <WarnIcon size={28} />}
        </span>
        <h2>{offline ? "No connection" : chunk ? "Update available" : "Something went wrong"}</h2>
        <p className="muted">
          {offline
            ? "This screen couldn't load because the phone is offline. Reload when you have signal."
            : chunk
              ? "A new version of Geo Tagging was released. Reload to continue."
              : "The app hit an unexpected problem. Reload to try again. If it keeps happening, tell your administrator."}
        </p>
        <button
          type="button"
          className="btn btn-primary"
          onClick={() => {
            window.location.reload();
          }}
        >
          Reload
        </button>
      </div>
    </main>
  );
}
