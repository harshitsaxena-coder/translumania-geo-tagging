/**
 * State of one verification visit, saved on the phone (IndexedDB draft) after every change. The
 * submission ID is created once and reused on every retry, so the server records the visit
 * exactly once even if the connection drops after it was saved.
 */
import type { components, UploadedImage } from "@geo/api-client";

import type { GeoFix } from "../../capture/useGeolocation";
import type { Answer, Answers } from "../common/extraFields";
import { conditionLabel, type Condition } from "../common/photo";

export type Asset = components["schemas"]["AssetSummary"];
export type VisitResult = components["schemas"]["VisitOut"];
export type VisitBody = components["schemas"]["VisitCreate"];
type Outcome = VisitResult["outcome"];

export interface Place {
  floor: string;
  room: string;
  exactLocation: string;
  condition: Condition | "";
}

/**
 * How the console was identified (E10). The tag token comes from the tapped link and is never
 * written to the phone's storage, so drafts hold only the visit's own fields.
 */
export type Identification =
  | { method: "NFC"; token: string; tagCode: string }
  | { method: "TAG_CODE"; tagCode: string } // typed from the printed label (E10-5)
  | { method: "LABEL_SCAN"; assetId: string; labelImageId: string }
  | { method: "MANUAL"; assetId: string; reason: string };

export interface VerifyState {
  step: number; // 0..2
  submissionId: string;
  tagCode: string; // shown in the header: the tag code, or the serial when the tag wasn't used
  was: Place; // what the console's record said when the visit started
  details: Place & { observations: string };
  photo?: { image: UploadedImage };
  extra?: Answers; // extra questions (E12-15); absent in drafts saved before they existed
}

export const STEPS = ["Console photo", "Check details", "Review"] as const;

export const draftId = (tagCode: string) => `verify:${tagCode}`;

/** One draft per console: by tag code when the tag was used, by console id otherwise. */
export const draftKey = (identification: Identification) =>
  identification.method === "NFC" || identification.method === "TAG_CODE"
    ? draftId(identification.tagCode)
    : `verify:asset:${identification.assetId}`;

/** Header line for the verification screens. */
export function identificationLabel(identification: Identification, serial: string): string {
  if (identification.method === "NFC") return `Verify console · tag ${identification.tagCode}`;
  if (identification.method === "TAG_CODE")
    return `Verify console · tag ${identification.tagCode} (typed)`;
  if (identification.method === "LABEL_SCAN") return `Verify console · label ${serial}`;
  return `Verify console · ${serial} (chosen nearby)`;
}

export function newVerifyState(tagCode: string, asset: Asset): VerifyState {
  const was: Place = {
    floor: asset.floor ?? "",
    room: asset.room ?? "",
    exactLocation: asset.exact_location ?? "",
    condition: asset.condition ?? "",
  };
  // Pre-filled from the record so an unchanged console is just "Continue"; condition must be
  // chosen again so it reflects what the engineer sees today.
  return {
    step: 0,
    submissionId: crypto.randomUUID(),
    tagCode,
    was,
    details: { ...was, condition: "", observations: "" },
  };
}

/** Same comparison as the server: case- and space-insensitive. */
export const sameText = (a: string, b: string) =>
  a.trim().split(/\s+/).join(" ").toLowerCase() === b.trim().split(/\s+/).join(" ").toLowerCase();

export interface Change {
  field: keyof Place;
  label: string;
  was: string;
  now: string;
}

const FIELD_LABEL: Record<keyof Place, string> = {
  floor: "Floor",
  room: "Room",
  exactLocation: "Exact location",
  condition: "Condition",
};

/** Fields the engineer changed compared with the record. */
export function changes(state: VerifyState): Change[] {
  const out: Change[] = [];
  for (const field of ["floor", "room", "exactLocation"] as const) {
    if (!sameText(state.details[field], state.was[field])) {
      out.push({
        field,
        label: FIELD_LABEL[field],
        was: state.was[field] || "—",
        now: state.details[field] || "—",
      });
    }
  }
  const { condition } = state.details;
  if (condition && state.was.condition && condition !== state.was.condition) {
    out.push({
      field: "condition",
      label: FIELD_LABEL.condition,
      was: conditionLabel(state.was.condition),
      now: conditionLabel(condition),
    });
  }
  return out;
}

/** Floor or room changes are reviewed by an administrator before the record changes. */
export const needsAdminReview = (state: VerifyState) =>
  changes(state).some((c) => c.field === "floor" || c.field === "room");

type IdentificationFields = Pick<VisitBody, "entry_method"> &
  Partial<
    Pick<VisitBody, "tag_token" | "tag_code" | "asset_id" | "label_image_id" | "manual_reason">
  >;

function identificationFields(identification: Identification): IdentificationFields {
  switch (identification.method) {
    case "NFC":
      return { entry_method: "NFC", tag_token: identification.token };
    case "TAG_CODE":
      return { entry_method: "TAG_CODE", tag_code: identification.tagCode };
    case "LABEL_SCAN":
      return {
        entry_method: "LABEL_SCAN",
        asset_id: identification.assetId,
        label_image_id: identification.labelImageId,
      };
    case "MANUAL":
      return {
        entry_method: "MANUAL",
        asset_id: identification.assetId,
        manual_reason: identification.reason,
      };
  }
}

export function visitBody(
  state: VerifyState,
  identification: Identification,
  fix: GeoFix,
  now = new Date(),
  extra: Record<string, Answer> = {},
): VisitBody | null {
  const { photo, details } = state;
  if (!photo || !details.condition) return null;
  const text = (value: string) => value.trim() || null;
  return {
    ...identificationFields(identification),
    submission_id: state.submissionId,
    photo_image_id: photo.image.id,
    floor: text(details.floor),
    room: text(details.room),
    exact_location: text(details.exactLocation),
    condition: details.condition,
    observations: text(details.observations),
    extra,
    lat: fix.lat,
    lng: fix.lng,
    gps_accuracy_m: fix.accuracy,
    captured_at: now.toISOString(),
  };
}

export const OUTCOME: Record<
  Outcome,
  { title: string; tone: "ok" | "warn" | "error"; lead: string }
> = {
  VERIFIED: {
    title: "Verified",
    tone: "ok",
    lead: "The console is where it should be. Thank you.",
  },
  NEEDS_REVIEW: {
    title: "Needs review",
    tone: "warn",
    lead: "Your visit is saved. An administrator will look at the points below.",
  },
  EXCEPTION: {
    title: "Exception",
    tone: "error",
    lead: "Your visit is saved, but something doesn't match. An administrator will follow up.",
  },
  PENDING: {
    title: "Saved",
    tone: "warn",
    lead: "Your visit is saved and will be checked.",
  },
};

/** What each rule means when it passes (shown under "Checks passed"). */
export const PASS_TEXT: Record<string, string> = {
  entry_method: "The console's NFC tag was used",
  geo_fence: "You were at the console's recorded position",
  gps_accuracy: "Your location was accurate",
  photo_reused: "The photo is new",
  photo_quality: "The photo is sharp and well lit",
  photo_freshness: "The photo was taken during this visit",
  location_change: "Floor and room unchanged",
  condition: "Condition: good",
};
