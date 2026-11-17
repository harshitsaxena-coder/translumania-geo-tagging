import { errorMessage, type GeoApi } from "@geo/api-client";
import { useEffect, useRef, useState } from "react";

import { CameraCapture } from "../../capture/CameraCapture";
import type { CapturedPhoto } from "../../capture/imageTools";
import type { GeoFix } from "../../capture/useGeolocation";
import { ExtraQuestions } from "../common/ExtraQuestions";
import { extraProblems, type ExtraField } from "../common/extraFields";
import { usePhotoUpload } from "../common/photo";
import { Chip, ConditionChoices, ConsolePhoto, Progress, Warnings } from "../common/ui";
import {
  addHospital,
  detailsFromPrefill,
  prefillLabel,
  searchHospitals,
  type Hospital,
  type RegisterState,
  type SerialSource,
  detailsProblems,
} from "./model";

export interface StepProps {
  geo: GeoApi;
  state: RegisterState;
  update: (patch: Partial<RegisterState>) => void;
  next: () => void;
  extraFields?: ExtraField[];
}

const SOURCE_LABEL: Record<SerialSource, string> = {
  barcode: "Barcode",
  ocr: "Read from label",
  device: "Barcode (phone)",
  typed: "Typed",
};

// ---------------------------------------------------------------- 1. label photo

export function LabelStep({ geo, state, update, next }: StepProps) {
  const upload = usePhotoUpload(geo, "LABEL_PHOTO");
  // Latest serial from the live scanner (a ref: it can arrive just before the shutter).
  const liveSerialRef = useRef<string | null>(null);
  const [pending, setPending] = useState<CapturedPhoto | null>(null);
  const [reading, setReading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [retake, setRetake] = useState(false);

  const process = async (photo: CapturedPhoto) => {
    setPending(photo);
    setError(null);
    const image = await upload.run(photo);
    if (!image) return;
    setReading(true);
    try {
      const prefill = await prefillLabel(geo, image.id);
      setPending(null);
      setRetake(false);
      update({
        label: { image, prefill, liveSerial: liveSerialRef.current },
        details: detailsFromPrefill(prefill, liveSerialRef.current),
      });
      if (image.warnings.length === 0) next();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setReading(false);
    }
  };

  if (state.label && !retake) {
    return (
      <section className="card">
        <h2>Label photo</h2>
        <Warnings image={state.label.image} />
        <p className="muted">
          {state.label.prefill.serial.value
            ? `Serial ${state.label.prefill.serial.value} read from the label.`
            : "The serial couldn't be read; you can type it on the next screen."}
        </p>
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

  return (
    <>
      {pending ? (
        <section className="card">
          <h2>Label photo</h2>
          <Progress progress={upload.progress} checking="Checking the photo…" />
          {reading && <div role="status">Reading the label…</div>}
          {(upload.error ?? error) && (
            <>
              <div className="alert alert-error" role="alert">
                {upload.error ?? error}
              </div>
              <div className="camera-actions">
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => setPending(null)}
                >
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
      ) : (
        <CameraCapture
          hint="Photograph the label so the REF line, the serial box and the barcode are all inside the frame."
          captureLabel="Take label photo"
          onSerial={(serial) => {
            liveSerialRef.current = serial;
          }}
          onCapture={(photo) => void process(photo)}
        />
      )}
    </>
  );
}

// ---------------------------------------------------------------- 2. details

export function DetailsStep({ state, update, next }: StepProps) {
  const prefill = state.label?.prefill;
  const options = prefill?.ref.options ?? [];
  const { details } = state;
  const [touched, setTouched] = useState(false);
  const problems = detailsProblems(details);
  const set = (patch: Partial<RegisterState["details"]>) => {
    update({ details: { ...details, ...patch } });
  };
  const suggestedSerial = prefill?.serial.value ?? state.label?.liveSerial ?? null;
  const serialEdited =
    suggestedSerial !== null &&
    details.serial.trim().toUpperCase() !== suggestedSerial.toUpperCase();

  return (
    <section className="card form">
      <h2>Check the details</h2>
      <p className="muted">Compare with the label. Correct anything that is wrong.</p>
      {prefill?.serial.match === false && (
        <div className="alert alert-error" role="alert">
          The barcode and the printed serial look different. Check the serial carefully.
        </div>
      )}
      <label className="field">
        <span>
          Serial number{" "}
          {serialEdited ? (
            <Chip tone="warn">Edited</Chip>
          ) : (
            <Chip>{SOURCE_LABEL[details.serialSource]}</Chip>
          )}
        </span>
        <input
          value={details.serial}
          inputMode="text"
          autoCapitalize="characters"
          onChange={(e) => set({ serial: e.target.value })}
        />
      </label>
      <label className="field">
        <span>
          Model (REF){" "}
          {prefill?.ref.value && details.ref === prefill.ref.value && <Chip>Read from label</Chip>}
        </span>
        <select
          value={details.refOther ? "__other" : details.ref}
          onChange={(e) =>
            e.target.value === "__other"
              ? set({ refOther: true, ref: "" })
              : set({ refOther: false, ref: e.target.value })
          }
        >
          <option value="" disabled>
            Choose…
          </option>
          {options.map((o) => (
            <option key={o} value={o}>
              {o}
            </option>
          ))}
          <option value="__other">Other…</option>
        </select>
      </label>
      {details.refOther && (
        <label className="field">
          Model as printed on the label
          <input
            value={details.ref}
            onChange={(e) => set({ ref: e.target.value })}
            maxLength={32}
          />
        </label>
      )}
      <label className="field">
        <span>
          Manufacturing date{" "}
          {prefill?.mfg_date.value && details.mfgDate === prefill.mfg_date.value && (
            <Chip>Read from label</Chip>
          )}
        </span>
        <input
          type="date"
          value={details.mfgDate}
          onChange={(e) => set({ mfgDate: e.target.value })}
        />
      </label>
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
          if (problems.length === 0) next();
        }}
      >
        Continue
      </button>
    </section>
  );
}

// ---------------------------------------------------------------- 3. hospital

export function HospitalStep({
  geo,
  state,
  update,
  next,
  fix,
}: StepProps & { fix: GeoFix | null }) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Hospital[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [newName, setNewName] = useState("");
  const [newCity, setNewCity] = useState("");
  const lat = fix?.lat;
  const lng = fix?.lng;

  useEffect(() => {
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      searchHospitals(geo, { q: query.trim() || undefined, lat, lng }, controller.signal)
        .then((items) => {
          setResults(items);
          setError(null);
        })
        .catch((err: unknown) => {
          if (!controller.signal.aborted) setError(errorMessage(err));
        });
    }, 300);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [geo, query, lat, lng]);

  const choose = (hospital: Hospital) => {
    update({ hospital });
    next();
  };

  const add = async () => {
    setError(null);
    try {
      choose(await addHospital(geo, { name: newName.trim(), city: newCity.trim(), lat, lng }));
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  return (
    <section className="card form">
      <h2>Which hospital?</h2>
      <label className="field">
        Search
        <input
          type="search"
          value={query}
          placeholder="Hospital name or city"
          onChange={(e) => setQuery(e.target.value)}
        />
      </label>
      {fix && !query && <p className="muted">Nearest first, based on your location.</p>}
      {error && (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      )}
      {results === null && !error && <div role="status">Loading hospitals…</div>}
      <ul className="pick-list" aria-label="Hospitals">
        {results?.map((h) => (
          <li key={h.id}>
            <button
              type="button"
              className={`pick ${state.hospital?.id === h.id ? "pick-selected" : ""}`}
              onClick={() => choose(h)}
            >
              <strong>{h.name}</strong>
              <span className="muted">
                {h.city}
                {h.distance_m != null && ` · ${(h.distance_m / 1000).toFixed(1)} km`}
                {h.status === "PENDING_REVIEW" && " · awaiting review"}
              </span>
            </button>
          </li>
        ))}
      </ul>
      {results?.length === 0 && <p className="muted">No hospitals found.</p>}
      {adding ? (
        <div className="form">
          <label className="field">
            Hospital name
            <input value={newName} onChange={(e) => setNewName(e.target.value)} maxLength={200} />
          </label>
          <label className="field">
            City
            <input value={newCity} onChange={(e) => setNewCity(e.target.value)} maxLength={100} />
          </label>
          <p className="muted">An administrator will check the new hospital.</p>
          <button
            type="button"
            className="btn btn-primary"
            disabled={newName.trim().length < 2 || newCity.trim().length < 2}
            onClick={() => void add()}
          >
            Add hospital
          </button>
        </div>
      ) : (
        <button type="button" className="btn btn-secondary" onClick={() => setAdding(true)}>
          Hospital not in the list? Add it
        </button>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- 4. where

export function WhereStep({ state, update, next, extraFields = [] }: StepProps) {
  const { where } = state;
  const [touched, setTouched] = useState(false);
  const problems = extraProblems(extraFields, state.extra);
  const set = (patch: Partial<RegisterState["where"]>) => {
    update({ where: { ...where, ...patch } });
  };
  return (
    <section className="card form">
      <h2>Where is the console?</h2>
      <label className="field">
        Floor
        <input
          value={where.floor}
          onChange={(e) => set({ floor: e.target.value })}
          maxLength={40}
        />
      </label>
      <label className="field">
        Room
        <input value={where.room} onChange={(e) => set({ room: e.target.value })} maxLength={80} />
      </label>
      <label className="field">
        Exact location
        <input
          value={where.exactLocation}
          placeholder="e.g. left of the door, next to the C-arm"
          onChange={(e) => set({ exactLocation: e.target.value })}
          maxLength={200}
        />
      </label>
      <ConditionChoices value={where.condition} onChange={(condition) => set({ condition })} />
      <ExtraQuestions
        fields={extraFields}
        answers={state.extra}
        onChange={(extra) => {
          update({ extra });
        }}
      />
      {touched && (!where.condition || problems.length > 0) && (
        <div className="alert alert-error" role="alert">
          {[...(where.condition ? [] : ["Choose the console's condition."]), ...problems].join(" ")}
        </div>
      )}
      <button
        type="button"
        className="btn btn-primary"
        onClick={() => {
          setTouched(true);
          if (where.condition && problems.length === 0) next();
        }}
      >
        Continue
      </button>
    </section>
  );
}

// ---------------------------------------------------------------- 5. console photo

export function PhotoStep({ geo, state, update, next, hint }: StepProps & { hint?: string }) {
  return (
    <ConsolePhoto
      geo={geo}
      photo={state.photo?.image}
      onPhoto={(image) => update({ photo: { image } })}
      next={next}
      {...(hint ? { hint } : {})}
    />
  );
}
