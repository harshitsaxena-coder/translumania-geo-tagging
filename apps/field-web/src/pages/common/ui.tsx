/** Screen pieces shared by registration (/register) and verification (/verify). */
import type { GeoApi, UploadedImage, UploadProgress } from "@geo/api-client";
import { useState, type ReactNode } from "react";

import { CameraCapture } from "../../capture/CameraCapture";
import type { CapturedPhoto } from "../../capture/imageTools";
import { AlertIcon, CheckIcon, ChevronIcon, CrossIcon } from "./icons";
import { CONDITIONS, usePhotoUpload, type Condition } from "./photo";

/**
 * Every screen's frame: navy header (eyebrow, title, optional step progress and a slot on the
 * right) above the content. On wide screens the whole frame sits in a centred app column.
 */
export function Shell({
  title,
  eyebrow = "NFC tag",
  steps,
  aside,
  children,
}: {
  title: string;
  eyebrow?: string;
  steps?: { names: readonly string[]; step: number };
  aside?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="screen">
      <header className="app-bar">
        <div className="app-bar-row">
          <div className="app-bar-titles">
            <div className="eyebrow">{eyebrow}</div>
            <h1>{title}</h1>
          </div>
          {steps && (
            <span className="app-bar-count" aria-live="polite">
              Step {steps.step + 1} of {steps.names.length}
            </span>
          )}
          {aside}
        </div>
        {steps && <StepBar steps={steps.names} step={steps.step} />}
      </header>
      <main className="content">{children}</main>
    </div>
  );
}

/** Segmented progress bar (names are read by screen readers). */
function StepBar({ steps, step }: { steps: readonly string[]; step: number }) {
  return (
    <ol className="steps" aria-label="Progress">
      {steps.map((name, i) => (
        <li key={name} className={i === step ? "on" : i < step ? "done" : ""}>
          <span className="sr-only">
            {name}
            {i < step ? " (done)" : i === step ? " (current)" : ""}
          </span>
        </li>
      ))}
    </ol>
  );
}

export type Tone = "ok" | "warn" | "error";

const TONE_ICON: Record<Tone, ReactNode> = {
  ok: <CheckIcon size={40} />,
  warn: <AlertIcon size={40} />,
  error: <CrossIcon size={40} />,
};

/** Outcome screen: a coloured status banner (icon + word + colour) above the details. */
export function ResultScreen({
  tone,
  eyebrow,
  title,
  lead,
  children,
  action,
}: {
  tone: Tone;
  eyebrow: string;
  title: string;
  lead: string;
  children?: ReactNode;
  action: ReactNode;
}) {
  return (
    <div className="screen">
      <header className={`result-hero result-${tone}`}>
        <span className="result-badge">{TONE_ICON[tone]}</span>
        <span className="result-eyebrow">{eyebrow}</span>
        <h1>{title}</h1>
        <p role={tone === "ok" ? "status" : "alert"}>{lead}</p>
      </header>
      <main className="content">{children}</main>
      <footer className="action-bar">{action}</footer>
    </div>
  );
}

/** A titled list inside a card, e.g. reasons to review or checks that passed. */
export function ListCard({
  label,
  name = label,
  tone,
  items,
}: {
  label: string;
  /** Accessible name of the region (defaults to the visible label). */
  name?: string;
  tone: "ok" | "warn" | "error" | "neutral";
  items: { key: string; text: ReactNode }[];
}) {
  if (items.length === 0) return null;
  return (
    <section className="card list-card" aria-label={name}>
      <h2 className="section-label">{label}</h2>
      <ul>
        {items.map((item) => (
          <li key={item.key} className={`list-item list-${tone}`}>
            <span className="list-icon">
              {tone === "ok" ? (
                <CheckIcon size={16} />
              ) : tone === "error" ? (
                <CrossIcon size={16} />
              ) : tone === "warn" ? (
                <AlertIcon size={16} />
              ) : (
                <ChevronIcon size={16} />
              )}
            </span>
            <span>{item.text}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function Chip({ children, tone = "info" }: { children: ReactNode; tone?: "info" | "warn" }) {
  return <span className={`chip chip-${tone}`}>{children}</span>;
}

export function Progress({
  progress,
  checking,
}: {
  progress: UploadProgress | null;
  checking: string;
}) {
  if (!progress) return null;
  return (
    <div role="status" aria-live="polite">
      {progress.phase === "uploading" ? (
        <>
          Uploading… {Math.round((progress.loaded / Math.max(progress.total, 1)) * 100)}%
          <progress value={progress.loaded} max={progress.total} />
        </>
      ) : (
        checking
      )}
    </div>
  );
}

export function Warnings({ image }: { image: UploadedImage }) {
  if (image.warnings.length === 0) return null;
  return (
    <div className="alert alert-error" role="alert">
      {image.warnings.join(" ")}
    </div>
  );
}

/**
 * Live camera → upload → quality warnings. A clean photo moves on by itself; a photo with
 * warnings stays on screen so the user can retake it or continue anyway.
 */
export function ConsolePhoto({
  geo,
  photo,
  onPhoto,
  next,
  hint = "Step back and photograph the whole console where it stands.",
}: {
  geo: GeoApi;
  photo: UploadedImage | undefined;
  onPhoto: (image: UploadedImage) => void;
  next: () => void;
  hint?: string;
}) {
  const upload = usePhotoUpload(geo, "VISIT_PHOTO");
  const [pending, setPending] = useState<CapturedPhoto | null>(null);
  const [retake, setRetake] = useState(false);

  const process = async (captured: CapturedPhoto) => {
    setPending(captured);
    const image = await upload.run(captured);
    if (!image) return;
    setPending(null);
    setRetake(false);
    onPhoto(image);
    if (image.warnings.length === 0) next();
  };

  if (photo && !retake) {
    return (
      <section className="card">
        <h2>Console photo</h2>
        <Warnings image={photo} />
        <p className="muted">Photo uploaded.</p>
        <div className="camera-actions">
          <button type="button" className="btn btn-secondary" onClick={() => setRetake(true)}>
            Retake
          </button>
          <button type="button" className="btn btn-primary" onClick={next}>
            Continue
          </button>
        </div>
      </section>
    );
  }
  if (pending) {
    return (
      <section className="card">
        <h2>Console photo</h2>
        <Progress progress={upload.progress} checking="Checking the photo…" />
        {upload.error && (
          <>
            <div className="alert alert-error" role="alert">
              {upload.error}
            </div>
            <div className="camera-actions">
              <button type="button" className="btn btn-secondary" onClick={() => setPending(null)}>
                Retake
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => void process(pending)}
              >
                Try again
              </button>
            </div>
          </>
        )}
      </section>
    );
  }
  return (
    <CameraCapture
      hint={hint}
      captureLabel="Take console photo"
      onCapture={(captured) => void process(captured)}
    />
  );
}

/** Condition as large radio "chips". */
export function ConditionChoices({
  value,
  onChange,
  legend = "Condition",
}: {
  value: Condition | "";
  onChange: (value: Condition) => void;
  legend?: ReactNode;
}) {
  return (
    <fieldset className="choices">
      <legend>{legend}</legend>
      {CONDITIONS.map((c) => (
        <label key={c.value} className={`choice ${value === c.value ? "choice-on" : ""}`}>
          <input
            type="radio"
            name="condition"
            value={c.value}
            checked={value === c.value}
            onChange={() => onChange(c.value)}
          />
          {c.label}
        </label>
      ))}
    </fieldset>
  );
}
