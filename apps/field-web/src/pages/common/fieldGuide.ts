/**
 * Guidance in the field app (E7-6): a short home-screen tour (driver.js, bundled; no third-party
 * requests) and first-time tip cards on the capture steps. What a user has seen is remembered on
 * this phone (no personal data). The same "show tours automatically" switch as the dashboard.
 */
import type { User } from "@geo/api-client";
import { driver, type DriveStep } from "driver.js";

import "driver.js/dist/driver.css";

const AUTO_KEY = "geo.tours.auto"; // "off" = never start the tour by itself
const seenKey = (userId: string) => `geo.guide.seen.${userId}`;

function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string | null) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    // storage blocked: guidance still works, it just isn't remembered
  }
}

export function seen(userId: string): string[] {
  try {
    const parsed: unknown = JSON.parse(read(seenKey(userId)) ?? "[]");
    return Array.isArray(parsed) ? (parsed as string[]) : [];
  } catch {
    return [];
  }
}

export function markSeen(userId: string, id: string) {
  write(seenKey(userId), JSON.stringify([...new Set([...seen(userId), id])]));
}

/** "Show tips again": every tip card and the tour come back. */
export function resetGuide(userId: string) {
  write(seenKey(userId), null);
}

export const autoTourOn = () => read(AUTO_KEY) !== "off";

const HOME_TOUR = "home-tour";

function homeSteps(role: User["role"]): DriveStep[] {
  const steps: DriveStep[] = [
    {
      element: '[data-tour="tap"]',
      popover: {
        title: "Tap the tag on the console",
        description:
          role === "SALES"
            ? "Hold the top of your phone against a new console's tag: registration opens here."
            : "Hold the top of your phone against the console's tag: the verification opens here.",
      },
    },
    {
      element: '[data-tour="check"]',
      popover: {
        title: "Check camera and GPS",
        description: "Once a day, before your first visit: it tests the camera and your location.",
      },
    },
  ];
  if (role === "ENGINEER")
    steps.push({
      element: '[data-tour="scan"]',
      popover: {
        title: "Tag not working?",
        description:
          "Photograph the console's label instead; as a last resort choose it from a list of consoles nearby.",
      },
    });
  steps.push({
    element: '[data-tour="account"]',
    popover: {
      title: "Help and sign out",
      description: "Open this menu to see this tour again, bring back the tips, or sign out.",
    },
  });
  return steps;
}

let running = false;

/** Runs the home tour; `force` replays it even if seen or switched off. */
export function startHomeTour(user: User, force = false) {
  if (running || (!force && (!autoTourOn() || seen(user.id).includes(HOME_TOUR)))) return;
  running = true;
  const tour = driver({
    showProgress: true,
    progressText: "{{current}} of {{total}}",
    nextBtnText: "Next",
    prevBtnText: "Back",
    doneBtnText: "Done",
    popoverClass: "geo-tour",
    steps: homeSteps(user.role),
    // Recorded as soon as the user closes or finishes it (not after the closing animation).
    onDestroyStarted: () => {
      running = false;
      markSeen(user.id, HOME_TOUR);
      tour.destroy();
    },
  });
  tour.drive();
}
