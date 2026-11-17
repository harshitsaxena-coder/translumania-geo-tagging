import { useEffect, useEffectEvent, useRef, useState } from "react";

import { decodeSerial, preloadDecoder } from "./barcode";
import { BLUR_THRESHOLD, captureFrame, frameImageData, type CapturedPhoto } from "./imageTools";

type CameraState = "starting" | "live" | "captured" | "denied" | "unavailable" | "insecure";

interface Props {
  /** Called when the user accepts a photo. */
  onCapture: (photo: CapturedPhoto) => void;
  /** Scan the label's DataMatrix while the preview runs and report the serial once. */
  onSerial?: (serial: string) => void;
  /** Shown above the preview, e.g. "Photograph the label so the barcode is inside the frame". */
  hint?: string;
  captureLabel?: string;
}

const SCAN_INTERVAL_MS = 300;

/**
 * Live camera only: no file picker or gallery, so every photo is taken on the spot (the visit's
 * proof of presence). Uses the rear camera, downscales to 1600 px and warns about blur before
 * the photo is used. Releases the camera when the screen closes.
 */
export function CameraCapture({ onCapture, onSerial, hint, captureLabel = "Take photo" }: Props) {
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const [state, setState] = useState<CameraState>("starting");
  const [photo, setPhoto] = useState<CapturedPhoto | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [serial, setSerial] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [restart, setRestart] = useState(0);
  // Latest callback without restarting the camera when the parent re-renders.
  const emitSerial = useEffectEvent((value: string) => {
    onSerial?.(value);
  });
  const scanning = onSerial !== undefined;
  // Environment problems are known up front (no effect needed).
  const blocked: CameraState | null = !window.isSecureContext
    ? "insecure"
    : !(navigator.mediaDevices as MediaDevices | undefined)?.getUserMedia
      ? "unavailable"
      : null;

  // Start / stop the camera.
  useEffect(() => {
    if (blocked) return;
    let cancelled = false;
    if (scanning) preloadDecoder();
    navigator.mediaDevices
      .getUserMedia({
        audio: false,
        video: {
          facingMode: { ideal: "environment" },
          width: { ideal: 1920 },
          height: { ideal: 1080 },
        },
      })
      .then(async (media) => {
        if (cancelled) {
          media.getTracks().forEach((t) => t.stop());
          return;
        }
        stream.current = media;
        if (video.current) {
          video.current.srcObject = media;
          await video.current.play().catch(() => undefined);
        }
        setState("live");
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        const name = err instanceof DOMException ? err.name : "";
        setState(name === "NotAllowedError" || name === "SecurityError" ? "denied" : "unavailable");
      });
    return () => {
      cancelled = true;
      stream.current?.getTracks().forEach((t) => t.stop());
      stream.current = null;
    };
  }, [restart, scanning, blocked]);

  // Live DataMatrix scanning while the preview runs.
  useEffect(() => {
    if (state !== "live" || !scanning || serial) return;
    let stopped = false;
    let running = false;
    const timer = window.setInterval(() => {
      const v = video.current;
      if (running || stopped || !v || v.videoWidth === 0) return;
      running = true;
      decodeSerial([frameImageData(v, 1280), frameImageData(v, 800)])
        .then((found) => {
          if (found && !stopped) {
            setSerial(found);
            emitSerial(found);
          }
        })
        .catch(() => undefined)
        .finally(() => {
          running = false;
        });
    }, SCAN_INTERVAL_MS);
    return () => {
      stopped = true;
      window.clearInterval(timer);
    };
  }, [state, scanning, serial]);

  // Release the preview's object URL when it changes or the screen closes.
  useEffect(
    () => () => {
      if (preview) URL.revokeObjectURL(preview);
    },
    [preview],
  );

  const take = async () => {
    if (!video.current) return;
    setBusy(true);
    try {
      const shot = await captureFrame(video.current);
      setPhoto(shot);
      setPreview(URL.createObjectURL(shot.blob));
      setState("captured");
    } finally {
      setBusy(false);
    }
  };

  const retake = () => {
    setPhoto(null);
    setPreview(null);
    setState("live");
  };

  const shown: CameraState = blocked ?? state;
  if (shown === "denied" || shown === "unavailable" || shown === "insecure") {
    const text = {
      denied:
        "Camera access is blocked. Allow the camera for this site in your browser settings, then try again.",
      unavailable: "No camera is available. Close other apps using the camera, then try again.",
      insecure: "The camera needs a secure connection. Open the app from its https:// address.",
    }[shown];
    return (
      <section className="card" aria-label="Camera">
        <div className="alert alert-error" role="alert">
          {text}
        </div>
        {shown !== "insecure" && (
          <button
            type="button"
            className="btn btn-secondary"
            style={{ marginTop: 12 }}
            onClick={() => {
              setState("starting");
              setRestart((n) => n + 1);
            }}
          >
            Try again
          </button>
        )}
      </section>
    );
  }

  const blurry = photo !== null && photo.blurScore < BLUR_THRESHOLD;

  return (
    <section className="card camera" aria-label="Camera">
      {hint && state !== "captured" && <p className="muted">{hint}</p>}
      <div className="camera-frame">
        <video
          ref={video}
          playsInline
          muted
          aria-label="Camera preview"
          hidden={state === "captured"}
        />
        {state === "captured" && preview && <img src={preview} alt="Captured photo" />}
        {state === "starting" && <div className="camera-overlay">Starting camera…</div>}
      </div>
      {scanning && serial && (
        <div className="alert alert-info" role="status">
          <span>
            Serial read from barcode: <strong>{serial}</strong>
          </span>
        </div>
      )}
      {state === "captured" ? (
        <>
          {blurry && (
            <div className="alert alert-error" role="alert">
              The photo looks blurry. Hold the phone steady and retake it.
            </div>
          )}
          <div className="camera-actions">
            <button type="button" className="btn btn-secondary" onClick={retake}>
              Retake
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => {
                if (photo) onCapture(photo);
              }}
            >
              {blurry ? "Use anyway" : "Use photo"}
            </button>
          </div>
        </>
      ) : (
        <button
          type="button"
          className="btn btn-primary"
          disabled={state !== "live" || busy}
          onClick={() => void take()}
        >
          {captureLabel}
        </button>
      )}
    </section>
  );
}
