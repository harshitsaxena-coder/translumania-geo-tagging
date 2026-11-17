import { useSession } from "@geo/react-session";
import { useState, type ReactNode } from "react";

import { markSeen, seen } from "./fieldGuide";

/** A tip shown on a step until the user taps "Got it" (E7-6). Comes back with "Show tips again". */
export function FirstTimeTip({
  id,
  title,
  children,
}: {
  id: string;
  title: string;
  children: ReactNode;
}) {
  const session = useSession();
  const userId = session.status === "signed-in" ? session.user.id : null;
  const [open, setOpen] = useState(() => userId !== null && !seen(userId).includes(id));
  if (!open || !userId) return null;
  return (
    <aside className="tip" aria-label={`Tip: ${title}`}>
      <strong>{title}</strong>
      <div className="tip-body">{children}</div>
      <button
        type="button"
        className="tip-close"
        onClick={() => {
          markSeen(userId, id);
          setOpen(false);
        }}
      >
        Got it
      </button>
    </aside>
  );
}
