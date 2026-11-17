import type { User } from "@geo/api-client";
import { Tour, type TourProps } from "antd";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router";

import { GuideContext, type Guide } from "./guideContext";
import { autoToursOn, markSeen, seenTours, toursFor, type TourId } from "./tours";

const target = (name: string) => document.querySelector<HTMLElement>(`[data-tour="${name}"]`);

/**
 * Runs the dashboard's guided tours (E12-16): opens the page a step belongs to, waits for its
 * element, then shows the step. The welcome tour starts by itself once per user on this device
 * (unless "Show tours automatically" is off in the Help menu).
 */
export function GuideProvider({ user, children }: { user: User; children: ReactNode }) {
  const navigate = useNavigate();
  const location = useLocation();
  const tours = useMemo(() => toursFor(user.role), [user.role]);
  // The welcome tour starts by itself once, when the dashboard opens on the Overview.
  const [active, setActive] = useState<TourId | null>(() =>
    location.pathname === "/" && autoToursOn() && !seenTours(user.id).includes("welcome")
      ? "welcome"
      : null,
  );
  const [current, setCurrent] = useState(0);
  const [readyStep, setReadyStep] = useState<string | null>(null); // "<tour>:<step>" shown

  const tour = tours.find((t) => t.id === active);
  const step = tour?.steps[current];
  const stepKey = tour ? `${tour.id}:${current}` : null;

  // Open the step's page, then wait (up to 3 s) for its element before showing the bubble.
  useEffect(() => {
    if (!step || !stepKey) return;
    if (step.path && location.pathname !== step.path) {
      void navigate(step.path);
      return;
    }
    let frames = 0;
    let handle = requestAnimationFrame(function wait() {
      if (target(step.target) || frames++ > 180) setReadyStep(stepKey);
      else handle = requestAnimationFrame(wait);
    });
    return () => {
      cancelAnimationFrame(handle);
    };
  }, [step, stepKey, location.pathname, navigate]);

  const finish = () => {
    if (active) markSeen(user.id, active);
    setReadyStep(null);
    setActive(null);
    setCurrent(0);
  };

  const steps: TourProps["steps"] = (tour?.steps ?? []).map((s) => ({
    title: s.title,
    description: s.description,
    target: () => target(s.target) ?? document.body,
  }));

  const guide = useMemo<Guide>(
    () => ({
      tours,
      start: (id) => {
        setReadyStep(null);
        setCurrent(0);
        setActive(id);
      },
    }),
    [tours],
  );

  return (
    <GuideContext value={guide}>
      {children}
      <Tour
        open={stepKey !== null && readyStep === stepKey}
        current={current}
        steps={steps}
        onChange={setCurrent}
        onClose={finish}
        onFinish={finish}
        indicatorsRender={(index, total) => (
          <span className="tour-count">
            {index + 1} / {total}
          </span>
        )}
      />
    </GuideContext>
  );
}
