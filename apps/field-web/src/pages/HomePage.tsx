import { initials, roleLabel } from "@geo/ui";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router";

import { useGeo, useSession } from "@geo/react-session";

import { resetGuide, startHomeTour } from "./common/fieldGuide";
import {
  BrandMark,
  CameraIcon,
  ChevronIcon,
  InfoIcon,
  NfcIcon,
  PhoneTapIcon,
} from "./common/icons";

export default function HomePage() {
  const session = useSession();
  const { session: actions } = useGeo();
  const navigate = useNavigate();
  const [menuOpen, setMenuOpen] = useState(false);
  const [tipsBack, setTipsBack] = useState(false);
  const accountRef = useRef<HTMLDivElement>(null);

  // Close the account menu on Escape or a tap outside it.
  useEffect(() => {
    if (!menuOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMenuOpen(false);
    };
    const onPointer = (e: PointerEvent) => {
      if (!accountRef.current?.contains(e.target as Node)) setMenuOpen(false);
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onPointer);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onPointer);
    };
  }, [menuOpen]);
  // The home tour, once per user on this phone (unless tours are switched off).
  const signedIn = session.status === "signed-in" ? session.user : null;
  useEffect(() => {
    if (signedIn) startHomeTour(signedIn);
  }, [signedIn]);

  if (session.status !== "signed-in") return null;
  const { user } = session;

  const signOut = () =>
    void actions.logout().finally(() => void navigate("/login", { replace: true }));

  return (
    <div className="screen">
      <header className="app-bar">
        <div className="app-bar-row">
          <div className="brand">
            <BrandMark size={32} />
            <span className="brand-name">Geo Tagging</span>
          </div>
          <div className="account" ref={accountRef} data-tour="account">
            <button
              type="button"
              className="avatar"
              aria-label="Account"
              aria-expanded={menuOpen}
              aria-controls="account-menu"
              onClick={() => setMenuOpen((open) => !open)}
            >
              {initials(user.full_name)}
            </button>
            {menuOpen && (
              <div className="account-menu" id="account-menu">
                <strong>{user.full_name}</strong>
                <span className="muted">{user.email}</span>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => {
                    setMenuOpen(false);
                    startHomeTour(user, true);
                  }}
                >
                  Show me around
                </button>
                <Link to="/help" className="btn btn-secondary">
                  Step-by-step guides
                </Link>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => {
                    resetGuide(user.id);
                    setMenuOpen(false);
                    setTipsBack(true);
                  }}
                >
                  Show tips again
                </button>
                <button type="button" className="btn btn-secondary" onClick={signOut}>
                  Sign out
                </button>
              </div>
            )}
          </div>
        </div>
        <div className="app-bar-titles">
          <h1>Hello, {user.full_name.split(" ")[0]}</h1>
          <div className="role-line">
            <span className="role-pill">{roleLabel[user.role]}</span>
            {user.region && <span>{user.region}</span>}
          </div>
        </div>
      </header>
      <main className="content">
        {tipsBack && (
          <div className="alert alert-info" role="status">
            Tips will show again on each step of your next visit.
          </div>
        )}
        <section className="card tap-card" data-tour="tap">
          <span className="tap-rings" aria-hidden="true">
            <span>
              <PhoneTapIcon size={44} />
            </span>
          </span>
          <h2>Tap a console's NFC tag</h2>
          <p className="muted">
            Hold the top of your phone against the tag on the console. The console opens here
            automatically.
          </p>
        </section>
        <Link to="/check" className="row-link" data-tour="check">
          <span className="row-icon">
            <CameraIcon />
          </span>
          <span className="row-text">
            <strong>Check camera &amp; GPS</strong>
            <span>Before your first visit of the day</span>
          </span>
          <ChevronIcon />
        </Link>
        {user.role === "ENGINEER" && (
          <Link to="/scan" className="row-link" data-tour="scan">
            <span className="row-icon">
              <NfcIcon />
            </span>
            <span className="row-text">
              <strong>Tag not working?</strong>
              <span>Type the tag code or scan the console label instead</span>
            </span>
            <ChevronIcon />
          </Link>
        )}
        {user.role === "SALES" && (
          <Link to="/code" className="row-link" data-tour="scan">
            <span className="row-icon">
              <NfcIcon />
            </span>
            <span className="row-text">
              <strong>Tag not working?</strong>
              <span>Type the tag code, or register without a tag</span>
            </span>
            <ChevronIcon />
          </Link>
        )}
        <div className="alert alert-info" role="note">
          <InfoIcon />
          <span>
            <strong>Tag not responding?</strong> On iPhone, unlock the screen first. On Android,
            check that NFC is switched on in Settings.
          </span>
        </div>
      </main>
    </div>
  );
}
