import { useCallback, useEffect, useRef, useState } from "react";

export interface GeoFix {
  lat: number;
  lng: number;
  /** Radius of uncertainty in metres (95% confidence per the Geolocation spec). */
  accuracy: number;
  /** Device time of the reading (ISO 8601). */
  capturedAt: string;
}

export type GeoStatus =
  | "locating" // waiting for a (good enough) reading
  | "ready" // reading within the target accuracy
  | "weak" // time is up; best reading is less accurate than the target
  | "denied" // user/browser refused location
  | "unavailable" // no position (GPS off, indoors with no signal)
  | "insecure" // page not served over HTTPS: browsers block location
  | "unsupported"; // no Geolocation API

export interface GeoState {
  status: GeoStatus;
  fix: GeoFix | null;
  retry: () => void;
}

export interface GeoOptions {
  /** Stop as soon as a reading is at least this accurate (metres). */
  targetAccuracyM?: number;
  /** Give up waiting for the target after this long and keep the best reading. */
  maxWaitMs?: number;
}

/** Environment problems are known up front, without waiting for the browser. */
function environmentStatus(): GeoStatus | null {
  if (!("geolocation" in navigator)) return "unsupported";
  if (!window.isSecureContext) return "insecure";
  return null;
}

/**
 * Location for registrations and visits. Watches the position and keeps the most accurate
 * reading until it reaches ``targetAccuracyM`` or ``maxWaitMs`` passes (GPS often starts with a
 * coarse Wi-Fi fix and improves over a few seconds). Stops the watch afterwards to save battery.
 */
export function useGeolocation({
  targetAccuracyM = 25,
  maxWaitMs = 20_000,
}: GeoOptions = {}): GeoState {
  const [status, setStatus] = useState<GeoStatus>("locating");
  const [fix, setFix] = useState<GeoFix | null>(null);
  const [attempt, setAttempt] = useState(0);
  const best = useRef<GeoFix | null>(null);
  const blocked = environmentStatus();

  useEffect(() => {
    if (blocked) return;
    best.current = null;

    let done = false;
    const finish = (next: GeoStatus) => {
      if (done) return;
      done = true;
      navigator.geolocation.clearWatch(watchId);
      window.clearTimeout(timer);
      setStatus(next);
    };

    const watchId = navigator.geolocation.watchPosition(
      (pos) => {
        const reading: GeoFix = {
          lat: pos.coords.latitude,
          lng: pos.coords.longitude,
          accuracy: pos.coords.accuracy,
          capturedAt: new Date(pos.timestamp).toISOString(),
        };
        if (!best.current || reading.accuracy < best.current.accuracy) {
          best.current = reading;
          setFix(reading);
        }
        if (reading.accuracy <= targetAccuracyM) finish("ready");
      },
      (err) => {
        if (err.code === err.PERMISSION_DENIED) finish("denied");
        else if (!best.current) finish("unavailable");
        else finish("weak");
      },
      { enableHighAccuracy: true, maximumAge: 0, timeout: maxWaitMs },
    );
    const timer = window.setTimeout(() => {
      finish(best.current ? "weak" : "unavailable");
    }, maxWaitMs);

    return () => {
      done = true;
      navigator.geolocation.clearWatch(watchId);
      window.clearTimeout(timer);
    };
  }, [attempt, targetAccuracyM, maxWaitMs, blocked]);

  const retry = useCallback(() => {
    // Reset in the event handler (not the effect), then start a fresh watch.
    setFix(null);
    setStatus("locating");
    setAttempt((n) => n + 1);
  }, []);

  return { status: blocked ?? status, fix: blocked ? null : fix, retry };
}
