import { ApiError, errorMessage, unwrap } from "@geo/api-client";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";

import { useGeo } from "@geo/react-session";

import { deleteDraft, loadDraft, saveDraft } from "../../capture/drafts";
import { GpsStatus } from "../../capture/GpsStatus";
import { useGeolocation } from "../../capture/useGeolocation";
import { VerifyTip } from "../common/tips";
import { ExtraQuestions } from "../common/ExtraQuestions";
import {
  cleanAnswers,
  extraProblems,
  useExtraFields,
  type ExtraField,
} from "../common/extraFields";
import { conditionLabel } from "../common/photo";
import {
  ConditionChoices,
  ConsolePhoto,
  ListCard,
  ResultScreen as Outcome,
  Shell,
} from "../common/ui";
import { Loading } from "../Loading";
import {
  changes,
  draftKey,
  identificationLabel,
  needsAdminReview,
  newVerifyState,
  OUTCOME,
  PASS_TEXT,
  sameText,
  STEPS,
  visitBody,
  type Asset,
  type Identification,
  type VerifyState,
  type VisitResult,
} from "./model";

/** The photo was cleaned up or already used: the only fix is a new photo. */
const PHOTO_GONE = new Set(["image_not_found", "image_in_use"]);

/**
 * The verification steps, whichever way the console was identified (tag tap, label scan or the
 * nearby list): console photo → check details (pre-filled from the record) → review with GPS →
 * result. Progress is saved on the phone after every change.
 */
export function VerifyFlow({
  asset,
  identification,
}: {
  asset: Asset;
  identification: Identification;
}) {
  const geo = useGeo();
  const extraFields = useExtraFields(geo, "verification");
  const gps = useGeolocation({ targetAccuracyM: 25, maxWaitMs: 30_000 });
  const key = draftKey(identification);
  const [state, setState] = useState<VerifyState | null>(null);
  const [result, setResult] = useState<VisitResult | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const started = useRef(false);

  // Restore this console's draft, if any (resumes after a reload or a closed tab).
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    const label =
      identification.method === "NFC" || identification.method === "TAG_CODE"
        ? identification.tagCode
        : asset.serial_number;
    void loadDraft(key)
      .catch(() => null)
      .then((saved) => {
        setState((saved?.fields as VerifyState | undefined) ?? newVerifyState(label, asset));
      });
  }, [asset, identification, key]);

  const update = (patch: Partial<VerifyState>) => {
    setState((current) => {
      if (!current) return current;
      const next = { ...current, ...patch };
      void saveDraft({ id: key, fields: { ...next }, photos: [] }).catch(
        () => undefined, // drafts are a convenience; never block the form on them
      );
      return next;
    });
  };

  if (result) return <ResultScreen result={result} />;
  if (!state) return <Loading label="Opening verification" />;

  const go = (step: number) => {
    setSubmitError(null);
    update({ step });
  };
  const next = () => {
    go(Math.min(state.step + 1, STEPS.length - 1));
  };

  const submit = async () => {
    if (!gps.fix) return;
    const body = visitBody(
      state,
      identification,
      gps.fix,
      new Date(),
      cleanAnswers(extraFields, state.extra),
    );
    if (!body) return;
    setSubmitting(true);
    setSubmitError(null);
    try {
      const saved = unwrap(await geo.api.POST("/api/v1/visits", { body }));
      await deleteDraft(key).catch(() => undefined);
      setResult(saved);
    } catch (err) {
      if (err instanceof ApiError && PHOTO_GONE.has(err.code)) {
        update({ photo: undefined, step: 0 });
        setSubmitError("The photo is no longer available. Please take it again.");
      } else {
        setSubmitError(errorMessage(err));
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Shell
      title={STEPS[state.step] ?? "Verify"}
      eyebrow={identificationLabel(identification, asset.serial_number)}
      steps={{ names: STEPS, step: state.step }}
    >
      {submitError && state.step === 0 && (
        <div className="alert alert-error" role="alert">
          {submitError}
        </div>
      )}

      <VerifyTip step={state.step} />
      {state.step === 0 && (
        <>
          <p className="muted">
            {asset.serial_number}
            {asset.hospital && ` · ${asset.hospital.name}`}
          </p>
          <ConsolePhoto
            geo={geo}
            photo={state.photo?.image}
            onPhoto={(image) => update({ photo: { image } })}
            next={next}
            {...(identification.method === "TAG_CODE"
              ? { hint: "Photograph the whole console, with the tag and its printed code visible." }
              : {})}
          />
        </>
      )}
      {state.step === 1 && (
        <DetailsStep state={state} update={update} next={next} extraFields={extraFields} />
      )}
      {state.step === 2 && (
        <>
          <Review state={state} asset={asset} />
          <GpsStatus geo={gps} />
          {submitError && (
            <div className="alert alert-error" role="alert">
              {submitError}
            </div>
          )}
          <button
            type="button"
            className="btn btn-primary"
            disabled={submitting || !gps.fix}
            onClick={() => void submit()}
          >
            {submitting ? "Submitting…" : "Submit verification"}
          </button>
          {!gps.fix && (
            <p className="muted">
              Verifying needs your location, to confirm you are at the console.
            </p>
          )}
        </>
      )}

      {state.step > 0 && (
        <button type="button" className="btn btn-secondary" onClick={() => go(state.step - 1)}>
          Back
        </button>
      )}
    </Shell>
  );
}

// ---------------------------------------------------------------- 2. details

function Was({ value, now }: { value: string; now: string }) {
  if (sameText(value, now)) return null;
  return <span className="was"> · was: {value || "—"}</span>;
}

function DetailsStep({
  state,
  update,
  next,
  extraFields,
}: {
  state: VerifyState;
  update: (patch: Partial<VerifyState>) => void;
  next: () => void;
  extraFields: ExtraField[];
}) {
  const { details, was } = state;
  const [touched, setTouched] = useState(false);
  const problems = extraProblems(extraFields, state.extra);
  const set = (patch: Partial<VerifyState["details"]>) => {
    update({ details: { ...details, ...patch } });
  };
  return (
    <section className="card form">
      <h2>Is everything still the same?</h2>
      <p className="muted">
        These come from the console's record. Change anything that is different.
      </p>
      <label className="field">
        <span>
          Floor
          <Was value={was.floor} now={details.floor} />
        </span>
        <input
          value={details.floor}
          className={sameText(details.floor, was.floor) ? undefined : "changed"}
          onChange={(e) => set({ floor: e.target.value })}
          maxLength={40}
        />
      </label>
      <label className="field">
        <span>
          Room
          <Was value={was.room} now={details.room} />
        </span>
        <input
          value={details.room}
          className={sameText(details.room, was.room) ? undefined : "changed"}
          onChange={(e) => set({ room: e.target.value })}
          maxLength={80}
        />
      </label>
      <label className="field">
        <span>
          Exact location
          <Was value={was.exactLocation} now={details.exactLocation} />
        </span>
        <input
          value={details.exactLocation}
          className={sameText(details.exactLocation, was.exactLocation) ? undefined : "changed"}
          placeholder="e.g. left of the door, next to the C-arm"
          onChange={(e) => set({ exactLocation: e.target.value })}
          maxLength={200}
        />
      </label>
      {needsAdminReview(state) && (
        <div className="alert alert-info" role="status">
          You changed the floor or room. An administrator will confirm it before the record changes.
        </div>
      )}
      <ConditionChoices
        value={details.condition}
        onChange={(condition) => set({ condition })}
        legend={
          <>
            Condition today
            {was.condition && (
              <span className="hint"> · last time: {conditionLabel(was.condition)}</span>
            )}
          </>
        }
      />
      <label className="field">
        Observations (optional)
        <textarea
          value={details.observations}
          placeholder="Anything the administrator should know"
          onChange={(e) => set({ observations: e.target.value })}
          maxLength={1000}
        />
      </label>
      <ExtraQuestions
        fields={extraFields}
        answers={state.extra}
        onChange={(extra) => {
          update({ extra });
        }}
      />
      {touched && (!details.condition || problems.length > 0) && (
        <div className="alert alert-error" role="alert">
          {[
            ...(details.condition ? [] : ["Choose the console's condition today."]),
            ...problems,
          ].join(" ")}
        </div>
      )}
      <button
        type="button"
        className="btn btn-primary"
        onClick={() => {
          setTouched(true);
          if (details.condition && problems.length === 0) next();
        }}
      >
        Continue
      </button>
    </section>
  );
}

// ---------------------------------------------------------------- 3. review

function Review({ state, asset }: { state: VerifyState; asset: Asset }) {
  const { details } = state;
  const changed = changes(state);
  return (
    <>
      <section className="card" aria-label="Summary">
        <dl className="kv">
          <dt>Serial</dt>
          <dd>{asset.serial_number}</dd>
          {asset.hospital && (
            <>
              <dt>Hospital</dt>
              <dd>
                {asset.hospital.name}, {asset.hospital.city}
              </dd>
            </>
          )}
          <dt>Location</dt>
          <dd>
            {[details.floor && `Floor ${details.floor}`, details.room, details.exactLocation]
              .filter((v) => v && v.trim())
              .join(" · ") || "—"}
          </dd>
          <dt>Condition</dt>
          <dd>{conditionLabel(details.condition)}</dd>
          {details.observations.trim() && (
            <>
              <dt>Observations</dt>
              <dd>{details.observations}</dd>
            </>
          )}
        </dl>
      </section>
      {changed.length > 0 && (
        <section className="card" aria-label="Changes">
          <h2>You changed</h2>
          <ul className="reasons">
            {changed.map((c) => (
              <li key={c.field}>
                {c.label}: {c.was} → {c.now}
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

// ---------------------------------------------------------------- result (E9-3)

function ResultScreen({ result }: { result: VisitResult }) {
  const copy = OUTCOME[result.outcome];
  const reasons = result.results.filter((r) => r.result !== "pass");
  const passed = result.results.filter((r) => r.result === "pass" && PASS_TEXT[r.rule]);
  return (
    <Outcome
      tone={copy.tone}
      eyebrow={`Visit saved · ${result.tag_code ? `tag ${result.tag_code}` : `serial ${result.asset.serial_number}`}`}
      title={copy.title}
      lead={copy.lead}
      action={
        <Link to="/" className="btn btn-primary">
          Done
        </Link>
      }
    >
      <ListCard
        name="Reasons"
        label={result.outcome === "EXCEPTION" ? "What doesn't match" : "To review"}
        tone={result.outcome === "EXCEPTION" ? "error" : "warn"}
        items={reasons.map((r) => ({ key: r.rule, text: r.message }))}
      />
      <ListCard
        label="Checks passed"
        tone="ok"
        items={passed.map((r) => ({ key: r.rule, text: PASS_TEXT[r.rule] }))}
      />
      <section className="card" aria-label="Console">
        <dl className="kv">
          <dt>Serial</dt>
          <dd>{result.asset.serial_number}</dd>
          {result.distance_m != null && (
            <>
              <dt>Distance</dt>
              <dd>
                {result.distance_m >= 1000
                  ? `${(result.distance_m / 1000).toFixed(1)} km`
                  : `${Math.round(result.distance_m)} m`}{" "}
                from the recorded position
              </dd>
            </>
          )}
        </dl>
      </section>
    </Outcome>
  );
}
