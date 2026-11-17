/**
 * Step-by-step guides for the field app (E12-17). Each picture is a real screenshot taken by
 * `make guides` (guides/field.guides.ts) and saved as public/help/<image>.jpg.
 */
import type { User } from "@geo/api-client";

export interface GuideStep {
  title: string;
  text: string;
  image: string;
}

export interface HelpGuide {
  id: string;
  title: string;
  summary: string;
  roles: User["role"][];
  steps: GuideStep[];
}

export const GUIDES: HelpGuide[] = [
  {
    id: "verify",
    title: "Verify a console",
    summary:
      "On every visit: tap the tag, take a photo, confirm the details, submit at the console.",
    roles: ["ENGINEER"],
    steps: [
      {
        title: "Tap the tag",
        text: "Hold the top of your phone against the tag on the console. The console opens in the app.",
        image: "field-verify-1",
      },
      {
        title: "Start the verification",
        text: "Check the serial number and hospital shown, then tap Start verification.",
        image: "field-verify-2",
      },
      {
        title: "Take a fresh photo",
        text: "The whole console, in its place. Photos are taken live, never from the gallery, and checked for blur and light.",
        image: "field-verify-3",
      },
      {
        title: "Is everything still the same?",
        text: "Floor, room and location come from the record. Change only what is different, choose the condition you see today, answer any extra questions.",
        image: "field-verify-4",
      },
      {
        title: "Submit at the console",
        text: "Your location is checked against where the console was registered. Submit while standing next to it.",
        image: "field-verify-5",
      },
      {
        title: "The result",
        text: "Verified: all good. Needs review or Exception: the reasons are listed, and an administrator follows up.",
        image: "field-verify-6",
      },
    ],
  },
  {
    id: "tag-not-working",
    title: "When the tag doesn't work",
    summary:
      "Try the tag again, type its printed code or scan the console's label, and only as a last resort choose from a list.",
    roles: ["ENGINEER"],
    steps: [
      {
        title: "Try once more",
        text: "Unlock an iPhone first; on Android switch NFC on in Settings. Then tap again.",
        image: "field-scan-1",
      },
      {
        title: "Type the tag code",
        text: "Type the code printed next to the tag (for example TG-0123) and verify as usual. Keep the tag and its code in the console photo: an administrator checks these visits.",
        image: "field-code-1",
      },
      {
        title: "Scan the label",
        text: "Photograph the white label: the server reads the serial and finds the console. Then verify as usual.",
        image: "field-scan-2",
      },
    ],
  },
  {
    id: "register",
    title: "Register a new console",
    summary:
      "For sales: tap a new tag, photograph the label, choose the hospital and location, photograph the console.",
    roles: ["SALES"],
    steps: [
      {
        title: "Tap a new tag",
        text: "Tap the tag stuck on the console. A new tag opens the registration.",
        image: "field-register-1",
      },
      {
        title: "Photograph the label",
        text: "Fill the frame with the label, straight on, without glare. The serial is read from its barcode.",
        image: "field-register-2",
      },
      {
        title: "Check the details",
        text: "Serial, model and manufacturing date as read from the label. Correct anything that is wrong.",
        image: "field-register-3",
      },
      {
        title: "Choose the hospital",
        text: "The nearest hospitals come first. If it is missing, add it for an administrator to check.",
        image: "field-register-4",
      },
      {
        title: "Where is it?",
        text: "Floor, room, exact location and condition.",
        image: "field-register-5",
      },
      {
        title: "Registered",
        text: "After the console photo and a last review, the console is registered and waits for its first verification.",
        image: "field-register-6",
      },
    ],
  },
  {
    id: "tag-not-working-sales",
    title: "When the tag doesn't work",
    summary:
      "Type the tag's printed code, or register the console without a tag and fit one later.",
    roles: ["SALES"],
    steps: [
      {
        title: "Type the tag code",
        text: "Home → Tag not working? Type the code printed next to the tag (for example TG-0123), then register as usual. An administrator checks these registrations.",
        image: "field-code-2",
      },
      {
        title: "No tag at all?",
        text: "If the tag is missing or its code can't be read, register the console without a tag and choose why. Your administrator is told.",
        image: "field-code-3",
      },
      {
        title: "Fit a tag later",
        text: "Stick a new tag on the console, tap it, choose “Fit this tag to a console that has no tag”, then pick the console from the list.",
        image: "field-fit-1",
      },
    ],
  },
];

export const guidesFor = (role: User["role"]) => GUIDES.filter((g) => g.roles.includes(role));
