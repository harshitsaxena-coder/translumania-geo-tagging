import { useSession } from "@geo/react-session";
import { Link, useParams } from "react-router";

import { Shell } from "../common/ui";
import { guidesFor } from "./guides";

/** Help (E12-17): illustrated guides for this user's role. */
export default function HelpPage() {
  const { guideId } = useParams();
  const session = useSession();
  if (session.status !== "signed-in") return null;
  const guides = guidesFor(session.user.role);
  const guide = guideId ? guides.find((g) => g.id === guideId) : undefined;

  if (guide) {
    return (
      <Shell title={guide.title} eyebrow="Help">
        <p className="muted">{guide.summary}</p>
        <ol className="guide-steps">
          {guide.steps.map((step, i) => (
            <li key={step.image} className="card guide-step">
              <h2>
                <span className="guide-number">{i + 1}</span> {step.title}
              </h2>
              <p>{step.text}</p>
              <img
                src={`/help/${step.image}.jpg`}
                alt={`${step.title}: screenshot`}
                loading="lazy"
                className="guide-shot"
              />
            </li>
          ))}
        </ol>
        <Link to="/help" className="btn btn-secondary">
          All guides
        </Link>
      </Shell>
    );
  }
  return (
    <Shell title="Help" eyebrow="Geo Tagging">
      {guides.map((g) => (
        <Link key={g.id} to={`/help/${g.id}`} className="row-link">
          <span className="row-text">
            <strong>{g.title}</strong>
            <span>{g.summary}</span>
          </span>
        </Link>
      ))}
      <Link to="/" className="btn btn-secondary">
        Back to home
      </Link>
    </Shell>
  );
}
