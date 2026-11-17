import { ApiError, errorMessage } from "@geo/api-client";
import { useState, type SubmitEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router";

import { useGeo, useSession } from "@geo/react-session";

import { BrandMark, CameraIcon, InfoIcon, NfcIcon, ShieldIcon } from "./common/icons";

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

interface FieldErrors {
  email?: string;
  password?: string;
}

/** What is wrong with each field, in plain words (empty = ready to send). */
function checkFields(email: string, password: string): FieldErrors {
  const errors: FieldErrors = {};
  const value = email.trim();
  if (!value) errors.email = "Enter your email address.";
  else if (!EMAIL.test(value))
    errors.email = "This isn't a valid email address (for example name@company.com, no spaces).";
  if (!password) errors.password = "Enter your password.";
  return errors;
}

function safeRedirect(from: unknown): string {
  return typeof from === "string" && from.startsWith("/") && !from.startsWith("//") ? from : "/";
}

export default function LoginPage() {
  const session = useSession();
  const { session: actions } = useGeo();
  const navigate = useNavigate();
  const location = useLocation();
  const target = safeRedirect((location.state as { from?: unknown } | null)?.from);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  // Field phones are usually personal devices; untick on a shared phone.
  const [remember, setRemember] = useState(true);
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  if (session.status === "signed-in") return <Navigate to={target} replace />;

  const onSubmit = async (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    const problems = checkFields(email, password);
    setFieldErrors(problems);
    if (problems.email || problems.password) return;
    setSubmitting(true);
    try {
      await actions.login(email.trim(), password, { remember });
      void navigate(target, { replace: true });
    } catch (err) {
      setError(
        err instanceof ApiError && err.status === 422
          ? "Enter a valid email and password."
          : errorMessage(err),
      );
    } finally {
      setSubmitting(false);
    }
  };

  const resuming = target.startsWith("/t/");

  return (
    <div className="auth">
      <aside className="auth-brand">
        <div className="brand">
          <BrandMark size={40} />
          <div className="brand-text">
            <span className="brand-name">Geo Tagging</span>
            <span className="brand-sub">for Translumania</span>
          </div>
        </div>
        <div className="auth-pitch">
          <h1>
            <span className="auth-welcome">Welcome back</span>
            <span className="auth-headline">Every console registered, located and verified.</span>
          </h1>
          <p>Sign in to register and verify consoles.</p>
          <ul className="auth-points">
            <li>
              <span className="auth-point-icon">
                <NfcIcon />
              </span>
              Tap a tag: the right form opens for your role
            </li>
            <li>
              <span className="auth-point-icon">
                <CameraIcon />
              </span>
              The label is read automatically from one photo
            </li>
            <li>
              <span className="auth-point-icon">
                <ShieldIcon />
              </span>
              Location and photo checks on every visit
            </li>
          </ul>
        </div>
        <p className="auth-foot">Made for phones: use it on your work phone in the field.</p>
      </aside>
      <main className="auth-main">
        <form className="auth-card" onSubmit={onSubmit} noValidate aria-labelledby="signin-title">
          <div>
            <h2 id="signin-title">Sign in</h2>
            <p className="muted">Use the work account your administrator gave you.</p>
          </div>
          {resuming && (
            <div className="alert alert-info" role="status">
              <InfoIcon />
              <span>Sign in to continue with the tag you tapped.</span>
            </div>
          )}
          {error && (
            <div className="alert alert-error" role="alert">
              {error}
            </div>
          )}
          <label className="field">
            Email
            <input
              type="email"
              autoComplete="username"
              inputMode="email"
              value={email}
              onChange={(e) => {
                setEmail(e.target.value);
                setFieldErrors(({ password: kept }) => ({ password: kept }));
              }}
              disabled={submitting}
              aria-invalid={fieldErrors.email !== undefined}
              aria-describedby={fieldErrors.email ? "email-error" : undefined}
            />
          </label>
          {fieldErrors.email && (
            <span className="field-error" id="email-error">
              {fieldErrors.email}
            </span>
          )}

          <label className="field">
            Password
            <input
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => {
                setPassword(e.target.value);
                setFieldErrors(({ email: kept }) => ({ email: kept }));
              }}
              disabled={submitting}
              aria-invalid={fieldErrors.password !== undefined}
              aria-describedby={fieldErrors.password ? "password-error" : undefined}
            />
          </label>
          {fieldErrors.password && (
            <span className="field-error" id="password-error">
              {fieldErrors.password}
            </span>
          )}

          <label className="check">
            <input
              type="checkbox"
              checked={remember}
              onChange={(e) => setRemember(e.target.checked)}
              disabled={submitting}
            />
            Keep me signed in on this phone
          </label>
          <button type="submit" className="btn btn-primary" disabled={submitting}>
            {submitting ? "Signing in…" : "Sign in"}
          </button>
          <p className="muted auth-note">
            {remember
              ? "You stay signed in on this phone."
              : "You'll be signed out when you close the browser."}{" "}
            Ask your administrator if you can't sign in.
          </p>
        </form>
      </main>
    </div>
  );
}
