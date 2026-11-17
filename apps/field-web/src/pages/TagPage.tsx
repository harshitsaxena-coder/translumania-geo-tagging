import { ApiError, unwrap, type components } from "@geo/api-client";
import { formatRelative } from "@geo/ui";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { useGeo, useSession } from "@geo/react-session";

import { Shell as AppShell } from "./common/ui";
import { Loading } from "./Loading";

type Resolution = components["schemas"]["TagResolveOut"];
type Asset = components["schemas"]["AssetSummary"];

/** Same shape the API accepts; anything else is not one of our tag links. */
export const TAG_TOKEN = /^[A-Za-z0-9_-]{16,64}$/;

type State =
  | { kind: "loading" }
  | { kind: "done"; result: Resolution }
  | { kind: "error"; title: string; message: string; retry: boolean };

function describeError(err: unknown): Extract<State, { kind: "error" }> {
  if (err instanceof ApiError) {
    if (err.code === "tag_not_found") {
      return { kind: "error", title: "Tag not recognised", message: err.message, retry: false };
    }
    if (err.status === 429) {
      return {
        kind: "error",
        title: "Too many taps",
        message: "Wait a minute, then tap the tag again.",
        retry: true,
      };
    }
    const ref = err.requestId ? ` (reference ${err.requestId.slice(0, 8)})` : "";
    return {
      kind: "error",
      title: "Couldn't open this tag",
      message: err.message + ref,
      retry: true,
    };
  }
  return {
    kind: "error",
    title: "No connection",
    message: "Check mobile data or Wi-Fi, then try again.",
    retry: true,
  };
}

/**
 * NFC landing route (/t/:token). Asks the API what this user can do with the tapped tag. The
 * token travels in a POST body (never a URL the API logs); the page URL itself is masked in the
 * gateway's access log.
 */
export default function TagPage() {
  const { token = "" } = useParams();
  const { api } = useGeo();
  const valid = TAG_TOKEN.test(token);
  const [state, setState] = useState<State>({ kind: "loading" });
  const started = useRef<string | null>(null);

  const resolve = useCallback(async () => {
    setState({ kind: "loading" });
    try {
      const result = unwrap(await api.POST("/api/v1/tags/resolve", { body: { token } }));
      setState({ kind: "done", result });
    } catch (err) {
      setState(describeError(err));
    }
  }, [api, token]);

  useEffect(() => {
    // Each tap is audited: resolve once per token, even when React re-runs effects (StrictMode).
    if (!valid || started.current === token) return;
    started.current = token;
    void resolve();
  }, [valid, token, resolve]);

  if (!valid) {
    return (
      <Shell title="Invalid tag link">
        <div className="alert alert-error" role="alert">
          This link is not a valid Geo Tagging tag. Tap the console's tag again, or ask your
          administrator to replace it.
        </div>
      </Shell>
    );
  }
  if (state.kind === "loading") return <Loading label="Opening tag" />;
  if (state.kind === "error") {
    return (
      <Shell title={state.title}>
        <div className="alert alert-error" role="alert">
          {state.message}
        </div>
        {state.retry && (
          <button type="button" className="btn btn-primary" onClick={() => void resolve()}>
            Try again
          </button>
        )}
        {!state.retry && <ScanInstead />}
      </Shell>
    );
  }
  return <TagAnswer result={state.result} base={`/t/${token}`} canFit />;
}

/**
 * What the user can do with a tag, found by a tap (/t/:token) or by its typed code
 * (/code/:code). `base` is where the register/verify screens live for this tag; `canFit` offers
 * fitting an unassigned tag to a console registered without one (only a tapped tag: it works).
 */
export function TagAnswer({
  result,
  base,
  canFit = false,
  typed = false,
}: {
  result: Resolution;
  base: string;
  canFit?: boolean;
  typed?: boolean;
}) {
  const navigate = useNavigate();
  const { tag, asset, outcome, message } = result;
  const fit = canFit && tag.status === "UNASSIGNED" && (
    <Link to={`${base}/fit`} className="row-link">
      <span className="row-text">
        <strong>Fit this tag to a console that has no tag</strong>
        <span>For a console that was registered without a working tag</span>
      </span>
    </Link>
  );
  const typedNote = typed && (
    <p className="muted small">
      You typed the tag's code, so an administrator will check this visit. Make sure the tag and its
      code are in the console photo.
    </p>
  );

  switch (outcome) {
    case "ready_to_register":
      return (
        <Shell title={`New tag ${tag.code}`} eyebrow="Register console">
          <section className="card">
            <p>{message}</p>
          </section>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => void navigate(`${base}/register`)}
          >
            Register this console
          </button>
          {typedNote}
          {fit}
        </Shell>
      );
    case "ready_to_verify":
      return (
        <Shell title="Verify console" eyebrow={`Tag ${tag.code}`}>
          {asset && <AssetCard asset={asset} />}
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => void navigate(`${base}/verify`)}
          >
            Start verification
          </button>
          {typedNote}
        </Shell>
      );
    case "already_registered":
    case "view_only":
      return (
        <Shell title="Already registered" eyebrow={`Tag ${tag.code}`}>
          <div className="alert alert-info" role="status">
            {message}
          </div>
          {asset && <AssetCard asset={asset} />}
        </Shell>
      );
    case "not_registered":
      return (
        <Shell title="Not registered yet" eyebrow={`Tag ${tag.code}`}>
          <div className="alert alert-info" role="status">
            {message}
          </div>
          {fit}
        </Shell>
      );
    case "asset_retired":
      return (
        <Shell title="Console retired" eyebrow={`Tag ${tag.code}`}>
          <div className="alert alert-error" role="alert">
            {message}
          </div>
        </Shell>
      );
    case "tag_revoked":
      return (
        <Shell title="Tag no longer in use" eyebrow={`Tag ${tag.code}`}>
          <div className="alert alert-error" role="alert">
            {message}
          </div>
          <ScanInstead />
        </Shell>
      );
  }
}

/** Engineers can still verify the console without its tag (E10). */
function ScanInstead() {
  const session = useSession();
  if (session.status !== "signed-in" || session.user.role !== "ENGINEER") return null;
  return (
    <Link to="/scan" className="btn btn-primary">
      Scan the console label instead
    </Link>
  );
}

function AssetCard({ asset }: { asset: Asset }) {
  const place = [asset.floor && `Floor ${asset.floor}`, asset.room, asset.exact_location]
    .filter(Boolean)
    .join(" · ");
  return (
    <section className="card" aria-label="Console">
      <dl className="kv">
        <dt>Serial</dt>
        <dd>{asset.serial_number}</dd>
        {(asset.ref_number ?? asset.model) && (
          <>
            <dt>Model</dt>
            <dd>{asset.ref_number ?? asset.model}</dd>
          </>
        )}
        {asset.hospital && (
          <>
            <dt>Hospital</dt>
            <dd>
              {asset.hospital.name}, {asset.hospital.city}
            </dd>
          </>
        )}
        {place && (
          <>
            <dt>Location</dt>
            <dd>{place}</dd>
          </>
        )}
        <dt>Last verified</dt>
        <dd>{formatRelative(asset.last_verified_at)}</dd>
      </dl>
    </section>
  );
}

function Shell({
  title,
  eyebrow = "NFC tag",
  children,
}: {
  title: string;
  eyebrow?: string;
  children: ReactNode;
}) {
  return (
    <AppShell title={title} eyebrow={eyebrow}>
      {children}
      <Link to="/" className="btn btn-secondary">
        Back to home
      </Link>
    </AppShell>
  );
}
