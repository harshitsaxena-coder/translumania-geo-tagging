import type { ReactNode } from "react";

import { CheckIcon, CrossIcon, InfoIcon, WarnIcon } from "../pages/common/icons";
import type { GeoState } from "./useGeolocation";

type Tone = "info" | "ok" | "warn" | "error";

const TONE_ICON: Record<Tone, ReactNode> = {
  info: <InfoIcon />,
  ok: <CheckIcon />,
  warn: <WarnIcon />,
  error: <CrossIcon />,
};

const MESSAGES: Record<GeoState["status"], { title: string; detail: string; tone: Tone }> = {
  locating: {
    title: "Finding your location…",
    detail: "Stay where the console is. This can take a few seconds indoors.",
    tone: "info",
  },
  ready: { title: "Location found", detail: "", tone: "ok" },
  weak: {
    title: "Location is approximate",
    detail: "Move near a window or step outside briefly, then try again.",
    tone: "warn",
  },
  denied: {
    title: "Location is blocked",
    detail:
      "Allow location for this site in your browser settings (iPhone: Settings → Safari → Location; Android: tap the lock icon in the address bar), then try again.",
    tone: "error",
  },
  unavailable: {
    title: "Location not available",
    detail: "Turn on location (GPS) in your phone's settings, then try again.",
    tone: "error",
  },
  insecure: {
    title: "Location needs a secure connection",
    detail: "Open the app from its https:// address.",
    tone: "error",
  },
  unsupported: {
    title: "This browser can't share location",
    detail: "Use Chrome on Android or Safari on iPhone.",
    tone: "error",
  },
};

/** Plain-language location status with accuracy and a retry button. */
export function GpsStatus({ geo }: { geo: GeoState }) {
  const message = MESSAGES[geo.status];
  const canRetry = !["locating", "ready", "insecure", "unsupported"].includes(geo.status);
  return (
    <section className="card" aria-label="Location" aria-live="polite">
      <div
        className={`alert alert-${message.tone}`}
        role={message.tone === "error" ? "alert" : "status"}
      >
        {TONE_ICON[message.tone]}
        <span>
          <strong>{message.title}</strong>
          {geo.fix && <span> (accurate to about {Math.round(geo.fix.accuracy)} m)</span>}
          {message.detail && <span className="alert-detail">{message.detail}</span>}
        </span>
      </div>
      {canRetry && (
        <button
          type="button"
          className="btn btn-secondary"
          style={{ marginTop: 12 }}
          onClick={geo.retry}
        >
          Try again
        </button>
      )}
    </section>
  );
}
