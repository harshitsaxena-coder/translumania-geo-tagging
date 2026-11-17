import { errorMessage, unwrap } from "@geo/api-client";
import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router";

import { useGeo } from "@geo/react-session";

import { GpsStatus } from "../../capture/GpsStatus";
import { useGeolocation } from "../../capture/useGeolocation";
import { InfoIcon } from "../common/icons";
import { ResultScreen, Shell } from "../common/ui";
import { Loading } from "../Loading";
import { distanceText, untaggedConsoles, type Console } from "../scan/api";
import { TAG_TOKEN } from "../TagPage";

type Phase =
  | { kind: "loading" }
  | { kind: "blocked"; title: string; message: string }
  | { kind: "choose"; tagCode: string }
  | { kind: "done"; tagCode: string; console: Console };

/**
 * Fit a new tag to a console that was registered without one (/t/:token/fit, E10-6). The tag
 * was just tapped, so it works; the console is chosen from the untagged consoles nearby.
 */
export default function FitPage() {
  const { token = "" } = useParams();
  const geo = useGeo();
  const [phase, setPhase] = useState<Phase>({ kind: "loading" });
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    if (!TAG_TOKEN.test(token)) {
      queueMicrotask(() => {
        setPhase({ kind: "blocked", title: "Invalid tag link", message: "Tap the tag again." });
      });
      return;
    }
    void (async () => {
      try {
        const res = unwrap(await geo.api.POST("/api/v1/tags/resolve", { body: { token } }));
        if (res.tag.status !== "UNASSIGNED") {
          setPhase({
            kind: "blocked",
            title: "Tag already in use",
            message: "Only a new tag can be fitted. This one is already linked or was revoked.",
          });
          return;
        }
        setPhase({ kind: "choose", tagCode: res.tag.code });
      } catch (err) {
        setPhase({ kind: "blocked", title: "Couldn't open this tag", message: errorMessage(err) });
      }
    })();
  }, [geo, token]);

  if (phase.kind === "loading") return <Loading label="Opening tag" />;
  if (phase.kind === "blocked") {
    return (
      <Shell title={phase.title}>
        <div className="alert alert-error" role="alert">
          {phase.message}
        </div>
        <Link to={`/t/${token}`} className="btn btn-secondary">
          Back
        </Link>
      </Shell>
    );
  }
  if (phase.kind === "done") {
    return (
      <ResultScreen
        tone="ok"
        eyebrow={`Tag ${phase.tagCode}`}
        title="Tag fitted"
        lead={`Tag ${phase.tagCode} is now linked to console ${phase.console.serial_number}. Tap it on the next visit.`}
        action={
          <Link to="/" className="btn btn-primary">
            Done
          </Link>
        }
      >
        {null}
      </ResultScreen>
    );
  }
  return (
    <Shell title="Fit this tag" eyebrow={`Tag ${phase.tagCode}`}>
      <ChooseConsole
        token={token}
        onFitted={(console) => setPhase({ kind: "done", tagCode: phase.tagCode, console })}
      />
      <Link to={`/t/${token}`} className="btn btn-secondary">
        Back
      </Link>
    </Shell>
  );
}

function ChooseConsole({
  token,
  onFitted,
}: {
  token: string;
  onFitted: (console: Console) => void;
}) {
  const geo = useGeo();
  const gps = useGeolocation({ targetAccuracyM: 25, maxWaitMs: 30_000 });
  const [consoles, setConsoles] = useState<Console[] | null>(null);
  const [selected, setSelected] = useState<Console | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const lat = gps.fix?.lat;
  const lng = gps.fix?.lng;

  useEffect(() => {
    if (lat === undefined || lng === undefined) return;
    const controller = new AbortController();
    untaggedConsoles(geo, lat, lng, controller.signal)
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

  const fit = async () => {
    if (!selected) return;
    setBusy(true);
    setError(null);
    try {
      unwrap(await geo.api.POST("/api/v1/tags/fit", { body: { token, asset_id: selected.id } }));
      onFitted(selected);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <div className="alert alert-info" role="note">
        <InfoIcon />
        <span>
          Stick the tag on the console first. Then choose that console below. Only consoles that
          have no tag are listed.
        </span>
      </div>
      <GpsStatus geo={gps} />
      {gps.fix && consoles === null && !error && (
        <div role="status">Finding consoles without a tag near you…</div>
      )}
      {consoles?.length === 0 && (
        <p className="muted">
          No consoles without a tag are recorded within 2 km of you. Ask your administrator to fit
          the tag from the dashboard.
        </p>
      )}
      {consoles && consoles.length > 0 && (
        <ul className="pick-list" aria-label="Consoles without a tag">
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
      {error && (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      )}
      <button
        type="button"
        className="btn btn-primary"
        disabled={!selected || busy}
        onClick={() => void fit()}
      >
        {busy ? "Fitting…" : selected ? `Fit tag to ${selected.serial_number}` : "Choose a console"}
      </button>
    </>
  );
}
