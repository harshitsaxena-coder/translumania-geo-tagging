import { useEffect, useState } from "react";

import { useGeo } from "@geo/react-session";

import { WifiOffIcon } from "./common/icons";

/**
 * Shown when the session can't be checked because the server is unreachable (weak signal in a
 * hospital basement, airplane mode). The device may still have a valid session, so this never
 * sends the user to the login page; it retries by itself as soon as the phone is back online.
 */
export function OfflineScreen() {
  const { session } = useGeo();
  const [retrying, setRetrying] = useState(false);

  const retry = async () => {
    setRetrying(true);
    try {
      await session.restore();
    } finally {
      setRetrying(false);
    }
  };

  useEffect(() => {
    const onOnline = () => void session.restore();
    window.addEventListener("online", onOnline);
    return () => {
      window.removeEventListener("online", onOnline);
    };
  }, [session]);

  return (
    <main className="center">
      <div className="card state-card">
        <span className="state-icon">
          <WifiOffIcon size={28} />
        </span>
        <h2>No connection</h2>
        <p className="muted">
          Geo Tagging can't reach the server. Check mobile data or Wi-Fi. You don't need to sign in
          again; this screen continues automatically when the connection is back.
        </p>
        <button
          type="button"
          className="btn btn-primary"
          onClick={() => void retry()}
          disabled={retrying}
        >
          {retrying ? "Retrying…" : "Try again"}
        </button>
      </div>
    </main>
  );
}
