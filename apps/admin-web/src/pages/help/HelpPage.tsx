import { ArrowLeftOutlined, PrinterOutlined } from "@ant-design/icons";
import { useSession } from "@geo/react-session";
import { Button, Card, Empty } from "antd";
import { Link, useParams } from "react-router";

import { guidesFor, type HelpGuide } from "./guides";

function GuideView({ guide }: { guide: HelpGuide }) {
  return (
    <article className="guide" aria-labelledby="guide-title">
      <header className="page-header no-print">
        <div>
          <Link to="/help" className="back-link">
            <ArrowLeftOutlined /> Help
          </Link>
        </div>
        <Button icon={<PrinterOutlined />} onClick={() => window.print()}>
          Print or save as PDF
        </Button>
      </header>
      <h1 id="guide-title">{guide.title}</h1>
      <p className="guide-summary">{guide.summary}</p>
      <ol className="guide-steps">
        {guide.steps.map((step, i) => (
          <li key={step.image} className="guide-step">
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
    </article>
  );
}

/** Help (E12-17): illustrated guides; each prints as a PDF for training. */
export default function HelpPage() {
  const { guideId } = useParams();
  const session = useSession();
  const admin = session.status === "signed-in" && session.user.role === "ADMIN";
  const guides = guidesFor(admin);

  if (guideId) {
    const guide = guides.find((g) => g.id === guideId);
    return (
      <div className="page">
        {guide ? <GuideView guide={guide} /> : <Empty description="This guide doesn't exist" />}
      </div>
    );
  }
  return (
    <div className="page">
      <header className="page-header">
        <div>
          <h1>Help</h1>
          <p>Step-by-step guides with pictures of the real screens. Each one prints as a PDF.</p>
        </div>
      </header>
      <div className="guide-list">
        {guides.map((g) => (
          <Link key={g.id} to={`/help/${g.id}`} className="guide-card-link">
            <Card hoverable title={g.title}>
              <p className="muted-small">{g.summary}</p>
              <span className="muted-small">{g.steps.length} steps</span>
            </Card>
          </Link>
        ))}
      </div>
    </div>
  );
}
