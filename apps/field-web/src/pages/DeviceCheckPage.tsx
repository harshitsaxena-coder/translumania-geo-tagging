import {
  errorMessage,
  uploadPhoto,
  type UploadedImage,
  type UploadProgress,
} from "@geo/api-client";
import { useState } from "react";
import { Link } from "react-router";

import { useGeo } from "@geo/react-session";

import { CameraCapture } from "../capture/CameraCapture";
import { GpsStatus } from "../capture/GpsStatus";
import { BLUR_THRESHOLD, type CapturedPhoto } from "../capture/imageTools";
import { useGeolocation } from "../capture/useGeolocation";

/**
 * "Check camera & GPS": lets field staff confirm, before a site visit, that their phone can
 * share location, use the camera, read the label barcode and upload a photo.
 */
export default function DeviceCheckPage() {
  const geo = useGeolocation();
  const { api, session } = useGeo();
  const [serial, setSerial] = useState<string | null>(null);
  const [photo, setPhoto] = useState<CapturedPhoto | null>(null);
  const [progress, setProgress] = useState<UploadProgress | null>(null);
  const [result, setResult] = useState<UploadedImage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cameraKey, setCameraKey] = useState(0);

  const testUpload = async () => {
    if (!photo) return;
    setError(null);
    setResult(null);
    try {
      setResult(
        await uploadPhoto({ api, session }, photo.blob, {
          kind: "LABEL_PHOTO",
          onProgress: setProgress,
        }),
      );
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setProgress(null);
    }
  };

  return (
    <div className="screen">
      <header className="app-bar">
        <div className="eyebrow">Before your visit</div>
        <h1>Check camera &amp; GPS</h1>
      </header>
      <main className="content">
        <GpsStatus geo={geo} />

        {photo ? (
          <section className="card" aria-label="Test photo">
            <h2>Test photo</h2>
            <p className="muted">
              {photo.width} × {photo.height} px · {Math.round(photo.blob.size / 1024)} KB ·
              sharpness {Math.round(photo.blurScore)}{" "}
              {photo.blurScore >= BLUR_THRESHOLD ? "(good)" : "(blurry)"}
            </p>
            {serial && (
              <p>
                Serial from barcode: <strong>{serial}</strong>
              </p>
            )}
            {progress && (
              <div role="status" aria-live="polite">
                {progress.phase === "uploading" ? (
                  <>
                    Uploading… {Math.round((progress.loaded / Math.max(progress.total, 1)) * 100)}%
                    <progress value={progress.loaded} max={progress.total} />
                  </>
                ) : (
                  "Checking the photo…"
                )}
              </div>
            )}
            {result && (
              <div
                className={`alert ${result.warnings.length ? "alert-error" : "alert-info"}`}
                role="status"
              >
                {result.warnings.length
                  ? result.warnings.join(" ")
                  : "Upload works. The photo passed the quality checks."}
              </div>
            )}
            {error && (
              <div className="alert alert-error" role="alert">
                {error}
              </div>
            )}
            <div className="camera-actions">
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  setPhoto(null);
                  setResult(null);
                  setError(null);
                  setCameraKey((k) => k + 1);
                }}
              >
                Take another
              </button>
              <button
                type="button"
                className="btn btn-primary"
                disabled={progress !== null}
                onClick={() => void testUpload()}
              >
                Test upload
              </button>
            </div>
          </section>
        ) : (
          <CameraCapture
            key={cameraKey}
            hint="Point the camera at a console's label: the serial is read from the barcode."
            captureLabel="Take a test photo"
            onSerial={setSerial}
            onCapture={setPhoto}
          />
        )}

        <Link to="/" className="btn btn-secondary">
          Back to home
        </Link>
      </main>
    </div>
  );
}
