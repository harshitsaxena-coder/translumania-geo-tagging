/**
 * Guided tours of the dashboard (E12-16). Each step points at an element marked with
 * `data-tour="<target>"`; a step with `path` first opens that page. Steps for actions a client
 * viewer can't take are left out for viewers.
 */
import type { User } from "@geo/api-client";

type Role = User["role"];

export type TourId = "welcome" | "alerts" | "setup";

export interface TourStep {
  target: string; // value of the element's data-tour attribute
  title: string;
  description: string;
  path?: string;
  adminOnly?: boolean;
}

export interface TourDefinition {
  id: TourId;
  title: string; // shown in the Help menu
  adminOnly?: boolean;
  steps: TourStep[];
}

export const TOURS: TourDefinition[] = [
  {
    id: "welcome",
    title: "Welcome tour",
    steps: [
      {
        target: "kpis",
        path: "/",
        title: "Your numbers at a glance",
        description:
          "Open alerts, consoles, how many were verified recently, and which are overdue for a visit. Click a number to see the list behind it.",
      },
      {
        target: "attention",
        path: "/",
        title: "What needs attention",
        description: "Open exceptions first, then overdue consoles. Start your day here.",
      },
      {
        target: "map",
        path: "/",
        title: "Console map",
        description:
          "Every console with a recorded position, coloured by status. Click a dot to open the console.",
      },
      {
        target: "nav",
        title: "Everything else",
        description:
          "Consoles, visits, alerts, hospitals and NFC tags. Administrators also manage users and settings here.",
      },
      {
        target: "help",
        title: "Help is always here",
        description:
          "Replay this tour, learn how to handle an alert, or set the system up step by step.",
      },
    ],
  },
  {
    id: "alerts",
    title: "How to handle an alert",
    steps: [
      {
        target: "alert-filters",
        path: "/alerts",
        title: "Find the alerts that matter",
        description:
          "Exceptions are listed first. Filter by status, type or severity, or search by serial number.",
      },
      {
        target: "alert-list",
        path: "/alerts",
        title: "Open an alert",
        description:
          "Click a row to see the evidence: the visit photo, where the engineer stood on a map, the distance, and every check.",
      },
      {
        target: "alert-list",
        path: "/alerts",
        adminOnly: true,
        title: "Decide",
        description:
          "Approve a relocation or accept a changed floor/room (the console record is updated), resolve with a note, or dismiss a false alarm. Every decision is in the audit trail.",
      },
      {
        target: "export",
        path: "/alerts",
        title: "Download",
        description: "Download the alerts you are looking at as a spreadsheet (CSV).",
      },
    ],
  },
  {
    id: "setup",
    title: "Set up the system",
    adminOnly: true,
    steps: [
      {
        target: "add-user",
        path: "/users",
        title: "1. Add your team",
        description:
          "Create accounts for sales people, service engineers, other administrators and client viewers.",
      },
      {
        target: "create-tags",
        path: "/tags",
        title: "2. Create NFC tags",
        description:
          "Create tags and save the file once: it holds the addresses to write onto the tags (see the tag-writing guide).",
      },
      {
        target: "import-hospitals",
        path: "/hospitals",
        title: "3. Import your hospitals",
        description:
          "Upload your hospital list. Each row is checked, located on the map, and shown to you before anything is saved.",
      },
      {
        target: "settings",
        path: "/settings",
        title: "4. Check the rules",
        description:
          "Allowed distance, photo checks, when a console is overdue, alert emails, extra questions on the field forms, data retention.",
      },
    ],
  },
];

export function toursFor(role: Role): TourDefinition[] {
  const admin = role === "ADMIN";
  return TOURS.filter((t) => admin || !t.adminOnly).map((t) => ({
    ...t,
    steps: t.steps.filter((s) => admin || !s.adminOnly),
  }));
}

// ---------------------------------------------------------------- remembered on this device

const seenKey = (userId: string) => `geo.tours.seen.${userId}`;
export const AUTO_KEY = "geo.tours.auto"; // "off" = never start tours by themselves

function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null; // storage blocked: tours still work, they just aren't remembered
  }
}

function write(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // ignore
  }
}

export function seenTours(userId: string): TourId[] {
  try {
    const parsed: unknown = JSON.parse(read(seenKey(userId)) ?? "[]");
    return Array.isArray(parsed) ? (parsed as TourId[]) : [];
  } catch {
    return [];
  }
}

export function markSeen(userId: string, id: TourId) {
  const seen = new Set(seenTours(userId));
  seen.add(id);
  write(seenKey(userId), JSON.stringify([...seen]));
}

export const autoToursOn = () => read(AUTO_KEY) !== "off";
export const setAutoTours = (on: boolean) => {
  write(AUTO_KEY, on ? "on" : "off");
};
