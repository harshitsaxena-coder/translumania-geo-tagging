import { errorMessage, type GeoApi } from "@geo/api-client";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";

import { useGeo, useSession } from "@geo/react-session";

import { CameraCapture } from "../../capture/CameraCapture";
import { GpsStatus } from "../../capture/GpsStatus";
import type { CapturedPhoto } from "../../capture/imageTools";
import { useGeolocation } from "../../capture/useGeolocation";
import { ChevronIcon, InfoIcon } from "../common/icons";
import { usePhotoUpload } from "../common/photo";
import { Progress, Shell } from "../common/ui";
import type { Identification } from "../verify/model";
import { VerifyFlow } from "../verify/VerifyFlow";
import {
  consoleBySerial,
  distanceText,
  identifyByLabel,
  nearbyConsoles,
  REASONS,
  type Console,
} from "./api";

type Phase =
  | { kind: "tips" }
  | { kind: "label" }
  | { kind: "confirm"; console: Console; labelImageId: string }
  | { kind: "nearby" }
  | { kind: "verify"; console: Console; identification: Identification };

const EYEBROW = "Tag not working?";

/**
 * "Can't tap NFC?" fallback (/scan, E10-4). Engineers identify the console by its label (the
 * server reads the label photo) or, as a last resort, choose it from the consoles near them with
 * a reason. Then the usual verification steps follow. Both fallbacks are flagged for review.
 */
export default function ScanPage() {
  const session = useSession();
  const geo = useGeo();
  const [phase, setPhase] = useState<Phase>({ kind: "tips" });

  if (session.status !== "signed-in") return null;
  if (session.user.role !== "ENGINEER") {
    return (
      <Shell title="Tag not working" eyebrow={EYEBROW}>
        <div className="alert alert-info" role="note">
          <InfoIcon />
          <span>
            Without a working tag, only service engineers can verify a console. To register a new
            console its tag must work: ask your administrator for a new tag.
          </span>
        </div>
        <Link to="/" className="btn btn-secondary">
          Back to home
        </Link>
      </Shell>
    );
  }

  if (phase.kind === "verify") {
    return <VerifyFlow asset={phase.console} identification={phase.identification} />;
  }

  if (phase.kind === "confirm") {
    const { console, labelImageId } = phase;
    return (
      <Shell title="Is this the console?" eyebrow={EYEBROW}>
        <p className="muted">Compare with the console in front of you.</p>
        <ConsoleCard console={console} />
        <button
          type="button"
          className="btn btn-primary"
          onClick={() =>
            setPhase({
              kind: "verify",
              console,
              identification: { method: "LABEL_SCAN", assetId: console.id, labelImageId },
            })
          }
        >
          Yes, verify this console
        </button>
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => setPhase({ kind: "label" })}
        >
          No, scan again
        </button>
      </Shell>
    );
  }

  if (phase.kind === "label") {
    return (
      <Shell title="Scan the label" eyebrow={EYEBROW}>
        <LabelStep
          geo={geo}
          onFound={(console, labelImageId) => setPhase({ kind: "confirm", console, labelImageId })}
          onNearby={() => setPhase({ kind: "nearby" })}
        />
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => setPhase({ kind: "tips" })}
        >
          Back
        </button>
      </Shell>
    );
  }

  if (phase.kind === "nearby") {
    return (
      <Shell title="Choose a nearby console" eyebrow={EYEBROW}>
        <NearbyStep
          geo={geo}
          onChoose={(console, reason) =>
            setPhase({
              kind: "verify",
              console,
              identification: { method: "MANUAL", assetId: console.id, reason },
            })
          }
        />
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => setPhase({ kind: "tips" })}
        >
          Back
        </button>
      </Shell>
    );
  }

  return (
    <Shell title="Tag not working" eyebrow="Find the console">
      <section className="card" aria-label="Try the tag again">
        <h2>Try the tag once more</h2>
        <ul className="tips">
          <li>Unlock the phone. iPhones read tags only when the screen is unlocked.</li>
          <li>On Android, check that NFC is switched on in Settings.</li>
          <li>
            Hold the top of the phone flat on the tag for two seconds. A thick or metal case can
            block it.
          </li>
        </ul>
      </section>
      <Link to="/code" className="btn btn-primary">
        Type the tag code
      </Link>
      <button
        type="button"
        className="btn btn-secondary"
        onClick={() => setPhase({ kind: "label" })}
      >
        Scan the console label
      </button>
      <button type="button" className="row-link" onClick={() => setPhase({ kind: "nearby" })}>
        <span className="row-text">
          <strong>Can't read the label?</strong>
          <span>Choose the console from a list of consoles near you</span>
        </span>
        <ChevronIcon />
      </button>
      <p className="muted small">
        All three are recorded as visits without a tag tap and are checked by an administrator.
      </p>
      <Link to="/" className="btn btn-secondary">
        Back to home
      </Link>
    </Shell>
  );
}

function ConsoleCard({ console }: { console: Console }) {
  const place = [console.floor && `Floor ${console.floor}`, console.room, console.exact_location]
    .filter(Boolean)
    .join(" · ");
  return (
    <section className="card" aria-label="Console">
      <dl className="kv">
        <dt>Serial</dt>
        <dd>{console.serial_number}</dd>
        {(console.ref_number ?? console.model) && (
          <>
            <dt>Model</dt>
            <dd>{console.ref_number ?? console.model}</dd>
          </>
        )}
        {console.hospital && (
          <>
            <dt>Hospital</dt>
            <dd>
              {console.hospital.name}, {console.hospital.city}
            </dd>
          </>
        )}
        {place && (
          <>
            <dt>Location</dt>
            <dd>{place}</dd>
          </>
        )}
      </dl>
    </section>
  );
}

// ---------------------------------------------------------------- label

function LabelStep({
  geo,
  onFound,
  onNearby,
}: {
  geo: GeoApi;
  onFound: (console: Console, labelImageId: string) => void;
  onNearby: () => void;
}) {
  const upload = usePhotoUpload(geo, "LABEL_PHOTO");
  // Latest serial from the live scanner (a ref: it can arrive just before the shutter).
  const liveSerial = useRef<string | null>(null);
  const [pending, setPending] = useState<CapturedPhoto | null>(null);
  const [reading, setReading] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const process = async (photo: CapturedPhoto) => {
    setPending(photo);
    setProblem(null);
    const image = await upload.run(photo);
    if (!image) return; // upload.error explains
    setReading(true);
    try {
      const out = await identifyByLabel(geo, image.id);
      if (out.console) {
        onFound(out.console, image.id);
        return;
      }
      const phoneSerial = liveSerial.current;
      if (!out.serial && phoneSerial) {
        // The server couldn't read the label but the phone's scanner did: use that serial (the
        // visit then asks an administrator to confirm the label).
        onFound(await consoleBySerial(geo, phoneSerial), image.id);
        return;
      }
      setProblem(
        out.serial
          ? `No console with serial ${out.serial} is registered. Check the label, or choose the console from the nearby list.`
          : "The label couldn't be read. Take the photo closer and straight on, or choose the console from the nearby list.",
      );
    } catch (err) {
      setProblem(errorMessage(err));
    } finally {
      setReading(false);
    }
  };

  if (pending) {
    const error = upload.error ?? problem;
    return (
      <section className="card">
        <h2>Label photo</h2>
        <Progress progress={upload.progress} checking="Checking the photo…" />
        {reading && <div role="status">Reading the label…</div>}
        {error && (
          <>
            <div className="alert alert-error" role="alert">
              {error}
            </div>
            <div className="camera-actions">
              <button type="button" className="btn btn-secondary" onClick={() => setPending(null)}>
                Retake
              </button>
              {upload.error ? (
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => void process(pending)}
                >
                  Try again
                </button>
              ) : (
                <button type="button" className="btn btn-primary" onClick={onNearby}>
                  Choose nearby
                </button>
              )}
            </div>
          </>
        )}
      </section>
    );
  }

  return (
    <>
      <CameraCapture
        hint="Photograph the console's label so the barcode and the serial box are inside the frame."
        captureLabel="Take label photo"
        onSerial={(serial) => {
          liveSerial.current = serial;
        }}
        onCapture={(photo) => void process(photo)}
      />
      <button type="button" className="row-link" onClick={onNearby}>
        <span className="row-text">
          <strong>Can't read the label?</strong>
          <span>Choose from consoles near you</span>
        </span>
        <ChevronIcon />
      </button>
    </>
  );
}

// ---------------------------------------------------------------- nearby (last resort)

const OTHER = "Other";

function NearbyStep({
  geo,
  onChoose,
}: {
  geo: GeoApi;
  onChoose: (console: Console, reason: string) => void;
}) {
  const gps = useGeolocation({ targetAccuracyM: 25, maxWaitMs: 30_000 });
  const [consoles, setConsoles] = useState<Console[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<Console | null>(null);
  const [reason, setReason] = useState("");
  const [other, setOther] = useState("");
  const [touched, setTouched] = useState(false);
  const lat = gps.fix?.lat;
  const lng = gps.fix?.lng;

  useEffect(() => {
    if (lat === undefined || lng === undefined) return;
    const controller = new AbortController();
    nearbyConsoles(geo, lat, lng, controller.signal)
      .then((items) => {
        setConsoles(items);
        setError(null);
      })
      .catch((err: unknown) => {
        if (!controller.signal.aborted) setError(errorMessage(err));
      });
    return () => {
      controller.abort();
    };
  }, [geo, lat, lng]);

  const reasonText = reason === OTHER ? other.trim() : reason;
  const problems = [
    !selected && "Choose the console.",
    !reason && "Choose why the tag and label couldn't be used.",
    reason === OTHER && reasonText.length < 3 && "Describe the reason.",
  ].filter(Boolean);

  return (
    <>
      <div className="alert alert-warn" role="note">
        <InfoIcon />
        <span>
          Use this only when neither the tag nor the label works. An administrator checks every
          console chosen this way.
        </span>
      </div>
      <GpsStatus geo={gps} />
      {error && (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      )}
      {gps.fix && consoles === null && !error && (
        <div role="status">Finding consoles near you…</div>
      )}
      {consoles?.length === 0 && (
        <p className="muted">
          No consoles are recorded within 2 km of you. Check that your location is accurate, or ask
          your administrator.
        </p>
      )}
      {consoles && consoles.length > 0 && (
        <ul className="pick-list" aria-label="Consoles near you">
          {consoles.map((c) => (
            <li key={c.id}>
              <button
                type="button"
                className={`pick ${selected?.id === c.id ? "pick-selected" : ""}`}
                aria-pressed={selected?.id === c.id}
                onClick={() => setSelected(c)}
              >
                <strong>{c.serial_number}</strong>
                <span className="muted">
                  {[c.hospital?.name, c.floor && `Floor ${c.floor}`, c.room]
                    .filter(Boolean)
                    .join(" · ")}
                  {c.distance_m != null && ` · ${distanceText(c.distance_m)}`}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <section className="card form" aria-label="Reason">
        <fieldset className="choices choices-2">
          <legend>Why couldn't the tag or label be used?</legend>
          {[...REASONS, OTHER].map((r) => (
            <label key={r} className={`choice ${reason === r ? "choice-on" : ""}`}>
              <input
                type="radio"
                name="reason"
                value={r}
                checked={reason === r}
                onChange={() => setReason(r)}
              />
              {r}
            </label>
          ))}
        </fieldset>
        {reason === OTHER && (
          <label className="field">
            Describe the reason
            <input value={other} onChange={(e) => setOther(e.target.value)} maxLength={300} />
          </label>
        )}
      </section>
      {touched && problems.length > 0 && (
        <div className="alert alert-error" role="alert">
          {problems.join(" ")}
        </div>
      )}
      <button
        type="button"
        className="btn btn-primary"
        onClick={() => {
          setTouched(true);
          if (selected && problems.length === 0) onChoose(selected, reasonText);
        }}
      >
        Verify the chosen console
      </button>
    </>
  );
}
