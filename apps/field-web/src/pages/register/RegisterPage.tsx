import { ApiError, errorMessage, unwrap, type components } from "@geo/api-client";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router";

import { useGeo, useSession } from "@geo/react-session";

import { deleteDraft, loadDraft, saveDraft } from "../../capture/drafts";
import { GpsStatus } from "../../capture/GpsStatus";
import { useGeolocation } from "../../capture/useGeolocation";
import { RegisterTip } from "../common/tips";
import { cleanAnswers, useExtraFields } from "../common/extraFields";
import { ListCard, ResultScreen, Shell } from "../common/ui";
import { canonicalCode } from "../code/code";
import { Loading } from "../Loading";
import { TAG_TOKEN } from "../TagPage";
import {
  draftId,
  FLAG_TEXT,
  newState,
  NO_TAG_REASONS,
  STEPS,
  viaFields,
  type RegisterState,
  type RegisterVia,
  type RegistrationResult,
} from "./model";
import { DetailsStep, HospitalStep, LabelStep, PhotoStep, WhereStep } from "./steps";

type Resolution = components["schemas"]["TagResolveOut"];
type Phase =
  | { kind: "loading" }
  | { kind: "blocked"; title: string; message: string }
  | { kind: "form"; state: RegisterState }
  | { kind: "done"; result: RegistrationResult };

/** Which tag the route identifies: /t/:token/register, /code/:code/register or /register/no-tag. */
function useVia(): { via: RegisterVia | null; back: string } {
  const { token, code } = useParams();
  return useMemo(() => {
    if (token !== undefined) {
      const via: RegisterVia | null = TAG_TOKEN.test(token) ? { method: "NFC", token } : null;
      return { via, back: `/t/${token}` };
    }
    if (code !== undefined) {
      const canonical = canonicalCode(code);
      const via: RegisterVia | null = canonical ? { method: "TAG_CODE", code: canonical } : null;
      return { via, back: "/code" };
    }
    return { via: { method: "MANUAL" }, back: "/code" };
  }, [token, code]);
}

/**
 * Sales registration: label photo → check details → hospital → location → console photo →
 * review → register. Progress is saved on the phone after every change. The tag is the one
 * tapped, the one whose code was typed, or none (a tag is fitted later).
 */
export default function RegisterPage() {
  const { via, back } = useVia();
  const session = useSession();
  const role = session.status === "signed-in" ? session.user.role : null;
  const geo = useGeo();
  const extraFields = useExtraFields(geo, "registration");
  const gps = useGeolocation({ targetAccuracyM: 25, maxWaitMs: 30_000 });
  const [phase, setPhase] = useState<Phase>({ kind: "loading" });
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const started = useRef(false);

  // Check the tag is still waiting for registration, then restore any saved draft.
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    const block = (title: string, message: string) => {
      queueMicrotask(() => {
        setPhase({ kind: "blocked", title, message });
      });
    };
    if (!via) {
      block("Invalid tag", "Tap the tag again, or type the code printed next to it.");
      return;
    }
    if (via.method === "MANUAL" && role !== "SALES") {
      block("Can't register", "Only sales staff register consoles.");
      return;
    }
    void (async () => {
      try {
        let tagCode = "";
        if (via.method !== "MANUAL") {
          const res: Resolution = unwrap(
            via.method === "NFC"
              ? await geo.api.POST("/api/v1/tags/resolve", { body: { token: via.token } })
              : await geo.api.POST("/api/v1/tags/lookup", { body: { code: via.code } }),
          );
          if (res.next_action !== "register") {
            setPhase({ kind: "blocked", title: "Can't register this tag", message: res.message });
            return;
          }
          tagCode = res.tag.code;
        }
        const saved = await loadDraft(draftId(tagCode)).catch(() => null);
        setPhase({
          kind: "form",
          state: (saved?.fields as RegisterState | undefined) ?? newState(tagCode),
        });
      } catch (err) {
        setPhase({ kind: "blocked", title: "Couldn't open this tag", message: errorMessage(err) });
      }
    })();
  }, [geo, via, role]);

  const update = (patch: Partial<RegisterState>) => {
    setPhase((p) => {
      if (p.kind !== "form") return p;
      const state = { ...p.state, ...patch };
      void saveDraft({ id: draftId(state.tagCode), fields: { ...state }, photos: [] }).catch(
        () => undefined, // drafts are a convenience; never block the form on them
      );
      return { kind: "form", state };
    });
  };

  if (phase.kind === "loading") return <Loading label="Opening registration" />;

  if (phase.kind === "blocked") {
    return (
      <Shell title={phase.title}>
        <div className="alert alert-error" role="alert">
          {phase.message}
        </div>
        <Link to={back} className="btn btn-secondary">
          Back
        </Link>
      </Shell>
    );
  }

  if (phase.kind === "done") {
    const { result } = phase;
    return (
      <ResultScreen
        tone="ok"
        eyebrow={result.tag ? `Tag ${result.tag.code}` : "No tag yet"}
        title="Console registered"
        lead={
          result.tag
            ? "The console is now linked to its tag. A service engineer verifies it on the next visit."
            : "The console is registered without a tag, and your administrator has been told. To fit a new tag later, tap it and choose “Fit this tag to a console that has no tag”."
        }
        action={
          <Link to="/" className="btn btn-primary">
            Done
          </Link>
        }
      >
        <section className="card" aria-label="Registered console">
          <dl className="kv">
            <dt>Serial</dt>
            <dd>{result.asset.serial_number}</dd>
            <dt>Model</dt>
            <dd>{result.asset.ref_number}</dd>
            <dt>Hospital</dt>
            <dd>
              {result.asset.hospital?.name}, {result.asset.hospital?.city}
            </dd>
            <dt>Status</dt>
            <dd>Waiting for the first verification visit</dd>
          </dl>
        </section>
        <ListCard
          name="For review"
          label="For the administrator to review"
          tone="warn"
          items={result.flags.map((f) => ({ key: f, text: FLAG_TEXT[f] ?? f }))}
        />
      </ResultScreen>
    );
  }

  const { state } = phase;
  const go = (step: number) => {
    setSubmitError(null);
    update({ step });
  };
  const next = () => {
    go(Math.min(state.step + 1, STEPS.length - 1));
  };
  const stepProps = { geo, state, update, next, extraFields };

  const reason = state.reason ?? "";
  const needsReason = via?.method === "MANUAL" && reason.trim().length < 3;

  const submit = async () => {
    const { label, photo, hospital, details, where } = state;
    if (!via || needsReason || !label || !photo || !hospital || !gps.fix || !where.condition)
      return;
    setSubmitting(true);
    setSubmitError(null);
    try {
      const result = unwrap(
        await geo.api.POST("/api/v1/registrations", {
          body: {
            ...viaFields(via, reason),
            submission_id: state.submissionId,
            label_image_id: label.image.id,
            photo_image_id: photo.image.id,
            serial_number: details.serial.trim(),
            ref_number: details.ref.trim(),
            mfg_date: details.mfgDate,
            hospital_id: hospital.id,
            floor: where.floor.trim() || null,
            room: where.room.trim() || null,
            exact_location: where.exactLocation.trim() || null,
            condition: where.condition,
            extra: cleanAnswers(extraFields, state.extra),
            lat: gps.fix.lat,
            lng: gps.fix.lng,
            gps_accuracy_m: gps.fix.accuracy,
            captured_at: new Date().toISOString(),
          },
        }),
      );
      await deleteDraft(draftId(state.tagCode)).catch(() => undefined);
      setPhase({ kind: "done", result });
    } catch (err) {
      setSubmitError(
        err instanceof ApiError || err instanceof Error
          ? errorMessage(err)
          : "Something went wrong. Try again.",
      );
    } finally {
      setSubmitting(false);
    }
  };

  const eyebrow =
    via?.method === "MANUAL"
      ? "Register console · no tag"
      : `Register console · tag ${state.tagCode}${via?.method === "TAG_CODE" ? " (typed)" : ""}`;

  return (
    <Shell
      title={STEPS[state.step] ?? "Register"}
      eyebrow={eyebrow}
      steps={{ names: STEPS, step: state.step }}
    >
      <RegisterTip step={state.step} />
      {state.step === 0 && <LabelStep {...stepProps} />}
      {state.step === 1 && <DetailsStep {...stepProps} />}
      {state.step === 2 && <HospitalStep {...stepProps} fix={gps.fix} />}
      {state.step === 3 && <WhereStep {...stepProps} />}
      {state.step === 4 && (
        <PhotoStep
          {...stepProps}
          {...(via?.method === "TAG_CODE"
            ? { hint: "Photograph the whole console, with the tag and its printed code visible." }
            : {})}
        />
      )}
      {state.step === 5 && (
        <>
          <section className="card" aria-label="Summary">
            <dl className="kv">
              <dt>Serial</dt>
              <dd>{state.details.serial}</dd>
              <dt>Model</dt>
              <dd>{state.details.ref}</dd>
              <dt>Made</dt>
              <dd>{state.details.mfgDate}</dd>
              <dt>Hospital</dt>
              <dd>
                {state.hospital?.name}, {state.hospital?.city}
              </dd>
              <dt>Location</dt>
              <dd>
                {[
                  state.where.floor && `Floor ${state.where.floor}`,
                  state.where.room,
                  state.where.exactLocation,
                ]
                  .filter(Boolean)
                  .join(" · ") || "—"}
              </dd>
              <dt>Condition</dt>
              <dd>{state.where.condition.replace("_", " ").toLowerCase()}</dd>
            </dl>
          </section>
          {via?.method === "MANUAL" && (
            <NoTagReason reason={reason} onChange={(value) => update({ reason: value })} />
          )}
          <GpsStatus geo={gps} />
          {submitError && (
            <div className="alert alert-error" role="alert">
              {submitError}
            </div>
          )}
          <button
            type="button"
            className="btn btn-primary"
            disabled={submitting || !gps.fix || needsReason}
            onClick={() => void submit()}
          >
            {submitting ? "Registering…" : "Register console"}
          </button>
          {!gps.fix && (
            <p className="muted">
              Registering needs your location, so the console's position is known.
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

/** Why there is no working tag: a quick choice, or "Other" with a typed reason. */
function NoTagReason({ reason, onChange }: { reason: string; onChange: (value: string) => void }) {
  const preset = (NO_TAG_REASONS as readonly string[]).includes(reason);
  const [other, setOther] = useState(!preset && reason !== "");
  return (
    <section className="card form" aria-label="Why there is no tag">
      <fieldset className="choices">
        <legend>Why is there no working tag?</legend>
        {NO_TAG_REASONS.map((r) => (
          <label key={r} className={`choice ${!other && reason === r ? "choice-on" : ""}`}>
            <input
              type="radio"
              name="no-tag-reason"
              checked={!other && reason === r}
              onChange={() => {
                setOther(false);
                onChange(r);
              }}
            />
            {r}
          </label>
        ))}
        <label className={`choice ${other ? "choice-on" : ""}`}>
          <input
            type="radio"
            name="no-tag-reason"
            checked={other}
            onChange={() => {
              setOther(true);
              onChange("");
            }}
          />
          Other
        </label>
      </fieldset>
      {other && (
        <label className="field">
          <span>Describe the reason</span>
          <input
            value={reason}
            maxLength={300}
            onChange={(e) => {
              onChange(e.target.value);
            }}
          />
        </label>
      )}
      <p className="muted small">An administrator is told, so a tag can be fitted.</p>
    </section>
  );
}
