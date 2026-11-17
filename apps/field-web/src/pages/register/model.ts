/**
 * State of one registration, persisted on the phone (IndexedDB draft) after every step so a
 * dropped connection, a reload or a closed tab never loses work. The submission ID is created
 * once and reused on every retry, so the server registers the console exactly once.
 */
import {
  ApiError,
  unwrap,
  type components,
  type GeoApi,
  type UploadedImage,
} from "@geo/api-client";

export type Prefill = components["schemas"]["PrefillOut"];
export type Hospital = components["schemas"]["HospitalOut"];
export type Condition = components["schemas"]["Condition"];
export type RegistrationResult = components["schemas"]["RegistrationOut"];

import type { Answers } from "../common/extraFields";

export type SerialSource = "barcode" | "ocr" | "device" | "typed";

export interface RegisterState {
  step: number; // 0..5
  submissionId: string;
  tagCode: string; // "" when registering without a tag
  reason?: string; // why there is no working tag (registering without one, E10-6)
  label?: { image: UploadedImage; prefill: Prefill; liveSerial: string | null };
  details: {
    serial: string;
    serialSource: SerialSource;
    ref: string;
    refOther: boolean;
    mfgDate: string; // YYYY-MM-DD
  };
  hospital?: Hospital;
  where: { floor: string; room: string; exactLocation: string; condition: Condition | "" };
  photo?: { image: UploadedImage };
  extra?: Answers; // extra questions (E12-15); absent in drafts saved before they existed
}

export const STEPS = [
  "Label photo",
  "Check details",
  "Hospital",
  "Where is it",
  "Console photo",
  "Review",
] as const;

export function newState(tagCode: string): RegisterState {
  return {
    step: 0,
    submissionId: crypto.randomUUID(),
    tagCode,
    details: { serial: "", serialSource: "typed", ref: "", refOther: false, mfgDate: "" },
    where: { floor: "", room: "", exactLocation: "", condition: "" },
  };
}

/** Fill the details from what was read off the label (barcode / OCR / live scan). */
export function detailsFromPrefill(
  prefill: Prefill,
  liveSerial: string | null,
): RegisterState["details"] {
  const serial = prefill.serial.value ?? liveSerial ?? "";
  const serialSource: SerialSource = prefill.serial.value
    ? (prefill.serial.source ?? "ocr")
    : liveSerial
      ? "device"
      : "typed";
  const knownRef = prefill.ref.value;
  return {
    serial,
    serialSource,
    ref: knownRef ?? prefill.ref.raw ?? "",
    refOther: !knownRef && Boolean(prefill.ref.raw),
    mfgDate: prefill.mfg_date.value ?? "",
  };
}

export const draftId = (tagCode: string) => `register:${tagCode || "no-tag"}`;

/**
 * How the new console's tag is identified: tapped (the token comes from the link and is never
 * stored on the phone), its printed code typed (E10-5), or no working tag at all (E10-6).
 */
export type RegisterVia =
  { method: "NFC"; token: string } | { method: "TAG_CODE"; code: string } | { method: "MANUAL" };

type ViaFields = Pick<
  components["schemas"]["RegistrationCreate"],
  "entry_method" | "tag_token" | "tag_code" | "manual_reason"
>;

export function viaFields(via: RegisterVia, reason: string): ViaFields {
  switch (via.method) {
    case "NFC":
      return { entry_method: "NFC", tag_token: via.token };
    case "TAG_CODE":
      return { entry_method: "TAG_CODE", tag_code: via.code };
    case "MANUAL":
      return { entry_method: "MANUAL", manual_reason: reason.trim() };
  }
}

/** Reasons offered when registering without a tag ("Other" lets the user type one). */
export const NO_TAG_REASONS = ["Tag missing", "Tag damaged", "Tag code can't be read"] as const;

export async function prefillLabel(geo: GeoApi, imageId: string): Promise<Prefill> {
  return unwrap(
    await geo.api.POST("/api/v1/registrations/prefill", { body: { image_id: imageId } }),
  );
}

export async function searchHospitals(
  geo: GeoApi,
  query: { q?: string; lat?: number; lng?: number },
  signal?: AbortSignal,
): Promise<Hospital[]> {
  const page = unwrap(
    await geo.api.GET("/api/v1/hospitals", { params: { query: { ...query, limit: 20 } }, signal }),
  );
  return page.items;
}

/** Add a missing hospital; if it already exists, the existing one is returned instead. */
export async function addHospital(
  geo: GeoApi,
  body: components["schemas"]["HospitalCreate"],
): Promise<Hospital> {
  try {
    return unwrap(await geo.api.POST("/api/v1/hospitals", { body }));
  } catch (err) {
    if (err instanceof ApiError && err.code === "hospital_exists") {
      const details = err.details as { hospital?: Hospital } | undefined;
      if (details?.hospital) return details.hospital;
    }
    throw err;
  }
}

/** Plain-language explanation of each review flag (shown after registering). */
export const FLAG_TEXT: Record<string, string> = {
  gps_weak: "The location was approximate. An administrator will confirm it.",
  ref_not_allowed: "The model number is not in the usual list. An administrator will check it.",
  hospital_pending_review: "The hospital you added will be checked by an administrator.",
  serial_barcode_ocr_mismatch: "The barcode and the printed serial looked different.",
  serial_corrected: "You changed the serial number that was read from the label.",
  label_photo_blurry: "The label photo was blurry.",
  label_photo_exposure: "The label photo was too dark or too bright.",
  label_photo_duplicate: "The label photo was uploaded before.",
  photo_blurry: "The console photo was blurry.",
  photo_exposure: "The console photo was too dark or too bright.",
  photo_duplicate: "The console photo was uploaded before.",
  tag_code_entry: "You typed the tag's code. An administrator will check the console photo.",
  registered_without_tag: "Registered without a tag. A tag needs to be fitted.",
};

/** What still needs fixing on the "Check details" step (empty = ready). */
const SERIAL = /^[A-Za-z0-9-]{3,64}$/;

export function detailsProblems(details: RegisterState["details"], today = new Date()): string[] {
  const problems: string[] = [];
  if (!SERIAL.test(details.serial.trim()))
    problems.push("Enter the serial number (letters and digits).");
  if (details.ref.trim().length < 2) problems.push("Choose or enter the model number (REF).");
  const mfg = new Date(`${details.mfgDate}T00:00:00Z`);
  if (!details.mfgDate || Number.isNaN(mfg.getTime()))
    problems.push("Enter the manufacturing date.");
  else if (mfg.getUTCFullYear() < 2010 || mfg > today)
    problems.push("Check the manufacturing date.");
  return problems;
}
