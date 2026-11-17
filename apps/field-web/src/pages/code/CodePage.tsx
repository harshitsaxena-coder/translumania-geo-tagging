import { ApiError, errorMessage, unwrap, type components } from "@geo/api-client";
import { useState, type SubmitEvent } from "react";
import { Link } from "react-router";

import { useGeo, useSession } from "@geo/react-session";

import { ChevronIcon } from "../common/icons";
import { Shell } from "../common/ui";
import { TagAnswer } from "../TagPage";
import { canonicalCode } from "./code";

type Resolution = components["schemas"]["TagResolveOut"];

/**
 * "Tag not working?" → type the tag's printed code (/code, E10-5). Used when the phone can't
 * read the tag. Sales staff can also register a console that has no working tag (E10-6).
 */
export default function CodePage() {
  const { api } = useGeo();
  const session = useSession();
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Resolution | null>(null);
  const isSales = session.status === "signed-in" && session.user.role === "SALES";

  if (result) {
    return <TagAnswer result={result} base={`/code/${result.tag.code}`} typed />;
  }

  const submit = async (e: SubmitEvent<HTMLFormElement>) => {
    e.preventDefault();
    const code = canonicalCode(text);
    if (!code) {
      setError("Type the code printed next to the tag, for example TG-0123.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      setResult(unwrap(await api.POST("/api/v1/tags/lookup", { body: { code } })));
    } catch (err) {
      setError(
        err instanceof ApiError && err.status === 429
          ? "Too many tries. Wait a minute, then try again."
          : errorMessage(err),
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <Shell title="Type the tag code" eyebrow="Tag not working">
      <section className="card" aria-label="Try the tag again">
        <h2>Try the tag once more</h2>
        <ul className="tips">
          <li>Unlock the phone. iPhones read tags only when the screen is unlocked.</li>
          <li>On Android, check that NFC is switched on in Settings.</li>
        </ul>
      </section>
      <form className="card form" onSubmit={(e) => void submit(e)} noValidate>
        <label className="field">
          <span>Tag code</span>
          <input
            name="code"
            value={text}
            onChange={(e) => {
              setText(e.target.value);
              setError(null);
            }}
            placeholder="TG-0123"
            autoCapitalize="characters"
            autoComplete="off"
            maxLength={16}
            aria-invalid={error !== null}
            aria-describedby="code-help"
          />
        </label>
        <p id="code-help" className="muted small">
          It's printed on the label next to the tag.
        </p>
        {error && (
          <div className="alert alert-error" role="alert">
            {error}
          </div>
        )}
        <button type="submit" className="btn btn-primary" disabled={busy}>
          {busy ? "Finding the tag…" : "Find the tag"}
        </button>
      </form>
      <p className="muted small">
        Visits started from a typed code are checked by an administrator.
      </p>
      {isSales && (
        <Link to="/register/no-tag" className="row-link">
          <span className="row-text">
            <strong>No tag, or the code can't be read?</strong>
            <span>Register the console without a tag. A tag is fitted later.</span>
          </span>
          <ChevronIcon />
        </Link>
      )}
      <Link to="/" className="btn btn-secondary">
        Back to home
      </Link>
    </Shell>
  );
}
