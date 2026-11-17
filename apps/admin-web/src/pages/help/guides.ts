/**
 * Step-by-step guides for the dashboard (E12-17). Each step's picture is a real screenshot taken
 * by `make guides` (guides/admin.guides.ts) and saved as public/help/<image>.jpg, so the pictures
 * always match the current screens.
 */
export interface GuideStep {
  title: string;
  text: string;
  image: string; // file name in /help/, without extension
}

export interface HelpGuide {
  id: string;
  title: string;
  summary: string;
  adminOnly?: boolean;
  steps: GuideStep[];
}

export const GUIDES: HelpGuide[] = [
  {
    id: "daily-check",
    title: "Your daily check",
    summary: "Five minutes each morning: what changed, what needs you, and what is overdue.",
    steps: [
      {
        title: "Start on the Overview",
        text: "The top row shows open alerts, the number of consoles, how many were verified recently and how many are overdue. Click a number to open the list behind it.",
        image: "admin-daily-1",
      },
      {
        title: "See what needs attention",
        text: "Open exceptions are listed first, then the number of overdue consoles. Click an exception to open it.",
        image: "admin-daily-2",
      },
      {
        title: "Open the alerts inbox",
        text: "Exceptions come first. Filter by type or severity, or search by serial number. Click a row to see its evidence.",
        image: "admin-daily-3",
      },
    ],
  },
  {
    id: "handle-alert",
    title: "Handle a location alert",
    summary:
      "An engineer verified a console far from where it was registered. Decide what happened.",
    steps: [
      {
        title: "Open the alert",
        text: "The panel shows the plain-language reason, the engineer, when and how the console was identified, and every check.",
        image: "admin-alert-1",
      },
      {
        title: "Compare on the map",
        text: "The navy dot is where the console was registered, the circle is the allowed distance, the coloured dot is where the engineer stood. The visit photo is next to it.",
        image: "admin-alert-2",
      },
      {
        title: "Decide",
        text: "If the console really moved, Approve relocation: its recorded position becomes the engineer's. If not, Resolve or Dismiss with a note. Every decision is kept in the audit trail.",
        image: "admin-alert-3",
      },
    ],
  },
  {
    id: "find-console",
    title: "Find a console and download data",
    summary: "Search, filter, see consoles on the map, open one, and download a spreadsheet.",
    steps: [
      {
        title: "Search and filter",
        text: "Search by serial, hospital or city; filter by status or overdue. The address in your browser keeps the filters, so you can share the view.",
        image: "admin-find-1",
      },
      {
        title: "Switch to the map",
        text: "Map shows the same consoles by position and status. Click a dot to open the console.",
        image: "admin-find-2",
      },
      {
        title: "The console page",
        text: "Its record, its map with the allowed distance, every visit with photos, and the audit trail of every change.",
        image: "admin-find-3",
      },
      {
        title: "Download CSV",
        text: "Downloads exactly the rows your filters show, ready for Excel. Consoles, Visits and Alerts each have this button.",
        image: "admin-find-4",
      },
    ],
  },
  {
    id: "setup",
    title: "Set up the system",
    summary: "Accounts, NFC tags, hospitals and rules: the first things to do.",
    adminOnly: true,
    steps: [
      {
        title: "Add your team",
        text: "Users → New user: name, email, role (sales, service engineer, administrator, client viewer) and a first password. Common passwords are refused.",
        image: "admin-setup-1",
      },
      {
        title: "Create NFC tags",
        text: "NFC tags → Create tags. Save the file when asked: it holds each tag's address for writing, and is shown only once.",
        image: "admin-setup-2",
      },
      {
        title: "Import your hospitals",
        text: "Hospitals → Import hospitals: upload the list, check each row, find positions on the map, then import. Nothing is deleted.",
        image: "admin-setup-3",
      },
      {
        title: "Check the rules",
        text: "Settings: allowed distance, photo checks, when a console is overdue, alert emails, extra questions on the field forms, and how long personal data is kept.",
        image: "admin-setup-4",
      },
    ],
  },
];

export const guidesFor = (admin: boolean) => GUIDES.filter((g) => admin || !g.adminOnly);
